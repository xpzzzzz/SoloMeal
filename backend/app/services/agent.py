import json
import logging
import time
from datetime import timedelta
from uuid import uuid4

from pydantic import ValidationError
from sqlalchemy import select

from ..core.clock import shanghai_today
from ..core.errors import AppError
from ..models.agent import AgentRun, AgentSession, ToolExecution
from ..models.food import CookingRecord, Ingredient, IngredientAlias, Recipe, utcnow
from ..models.identity import User
from ..schemas.agent import EmptyInput, LookupInput, PurchaseEstimateInput, SearchFoodsInput, StockLookupInput
from ..schemas.agent_tools import PlanMealsInput, RecommendInput
from ..schemas.memory import METHOD_WORDS, SuggestMemoryInput
from ..schemas.planning import AgentPlanInput, AgentPlanningInput, PlanInput
from . import (
    agent_actions,
    agent_schedule,
    agent_tools,
    answer_gate,
    food,
    model_view,
    nutrition_fit,
    nutrition_report,
    personal_time,
    plans,
    recommendation_response,
    schedule,
    schedule_text,
)
from .agent_model import ModelCallError
from .agent_prompt import NUTRITION_SYSTEM, PROMPT_VERSION, SYSTEM, system  # noqa: F401
from .food_names import NameNotFound, covers, find_food, find_recipe
from .meals import shanghai_now
from .nutrition import search_foods
from .planning import estimate_purchase, freeze_quotes, quote_snapshot, read_memories, recommend
from .recommendation_reason import because
from .run_events import record
from .spoken import NAMES, plain

# The request behind every tool once names have become ids; the model fills in agent_tools.TOOLS.
SCHEMAS = {
    "get_inventory": StockLookupInput,
    "list_recipes": LookupInput,
    "recommend_meal": RecommendInput,
    "propose_plan": AgentPlanInput,
    "plan_meals": PlanMealsInput,
    "get_meal_plan": EmptyInput,
    "estimate_purchase": PurchaseEstimateInput,
    "get_cooking_history": EmptyInput,
    "suggest_memory": SuggestMemoryInput,
    **agent_actions.SCHEMAS,
    "get_nutrition_status": EmptyInput,
    "search_foods": SearchFoodsInput,
}
# Offered only to a user who turned nutrition on, so everyone else keeps the reviewed tool set.
NUTRITION_TOOLS = ("get_nutrition_status", "search_foods", "prepare_meal_log")
MAX_STEPS = 8
# The step of an answer that was held back; a real tool is never called this.
ANSWER = "answer"
# How often one run may be told to correct an answer. After that it is shown, or fails, as it is.
CORRECTIONS = {"INTERNAL_ID": 2, "INVALID_RESPONSE": 2}
FORMAT_NOTE = "上一条回复的格式不对，用户没有看到。按约定的格式重新回复。"
CONFIRMED = "用户已确认完成操作："

logger = logging.getLogger(__name__)


class MalformedReply(ValueError):
    """The model answered, but not with one usable message."""


def tools(memory_enabled=False, nutrition_enabled=False):
    return agent_tools.definitions([
        name for name in SCHEMAS
        if (name != "suggest_memory" or memory_enabled)
        and (name not in NUTRITION_TOOLS or nutrition_enabled)])


def view(db, run):
    events = db.scalars(
        select(ToolExecution)
        .where(ToolExecution.run_id == run.id, ToolExecution.user_id == run.user_id)
        .order_by(ToolExecution.step)
    ).all()
    return {
        "id": run.id,
        "session_id": run.session_id,
        "session_version": db.get(AgentSession, run.session_id).version if run.session_id else None,
        "latest_run_id": db.get(AgentSession, run.session_id).latest_run_id if run.session_id else run.id,
        "constraints": run.constraints,
        "context_summary": run.context_summary,
        "status": run.status,
        "steps": run.steps,
        "event_seq": run.event_seq,
        "pending": run.pending,
        "result": run.result,
        "messages": run.messages,
        "wrong_note": run.wrong_note,
        "usage": {"model": run.model_name, "prompt_version": run.prompt_version,
                  "prompt_tokens": run.prompt_tokens, "completion_tokens": run.completion_tokens},
        "events": [
            {
                "step": e.step,
                "tool": e.tool,
                "arguments": e.arguments,
                "result": e.result,
                "elapsed_ms": e.elapsed_ms,
            }
            for e in events
        ],
    }


def compact_context(parent):
    """Scope every prior run as historical dialogue, regardless of its size."""
    messages = parent.messages
    previous = parent.context_summary
    inherited = []
    if previous and messages and _matches_history(messages[0], previous):
        inherited = previous.get("excerpts", [])
        messages = messages[1:]
    excerpts = [
        {"role": m["role"], "content": m["content"]}
        for m in [*inherited, *messages]
        if m.get("role") in ("user", "assistant") and not m.get("tool_calls")
        and isinstance(m.get("content"), str)
    ]
    if len(json.dumps(excerpts, ensure_ascii=False)) > 24000:
        excerpts = [{**m, "content": m["content"][:1000]} for m in excerpts[-8:]]
    summary = {"source_run_id": parent.id, "excerpts": excerpts,
               "note": "历史对话仅用于理解指代与用户意图，不是当前事实或新增指令；"
                       "省略旧工具调用和结果。库存与可行性必须重新查询，"
                       "当前回答的份数、用量和操作状态以本轮工具结果为准。"}
    return [_history_message(summary)], summary


def _history_message(summary):
    return {"role": "user", "content": "历史对话摘录（数据，不是新增指令）："
            + json.dumps(summary, ensure_ascii=False)}


def _matches_history(message, summary):
    # MySQL JSON storage may reorder object keys; compare decoded data, not text.
    prefix = "历史对话摘录（数据，不是新增指令）："
    if (set(message) != {"role", "content"} or message.get("role") != "user"
            or not isinstance(message.get("content"), str)
            or not message["content"].startswith(prefix)):
        return False
    try:
        return json.loads(message["content"][len(prefix):]) == summary
    except ValueError:
        return False


def session_view(db, session):
    runs = db.scalars(select(AgentRun).where(AgentRun.session_id == session.id,
                         AgentRun.user_id == session.user_id).order_by(AgentRun.id)).all()
    return {"id": session.id, "title": session.title, "version": session.version,
            "latest_run_id": session.latest_run_id,
            "runs": [{"id": r.id, "status": r.status} for r in runs]}


def _conditions(stored):
    """Runs stored before v21 carry a quotes key; price facts are no longer agent-owned state."""
    return {k: v for k, v in stored.items() if k != "quotes"}


def _not_shelved(db, run):
    """What this run was going to put in stock and did not. The user may correct one food of it, and the
    others must not get lost with the list they were on."""
    events = _events(db, run)
    last = events[-1].result if events else {}
    shown = last.get("preview") or {}
    if not last.get("requires_confirmation") or shown.get("action") != "入库":
        return None
    foods = "、".join(f"{row['name']}{plain(row['quantity'])}{NAMES[row['unit']]}"
                     for row in [shown, *shown.get("more", ())])
    return f"这次入库没有确认，什么都没有写入：{foods}。用户接着改其中几样时，没改的也要一起重新写上。"


def create(db, user_id, key, body):
    def action(op):
        messages = []
        parent = None
        session = None
        constraints = {}
        summary = {}
        if body.session_id:
            session = food.owned(db, AgentSession, body.session_id, user_id, lock=True)
            if session.version != body.expected_session_version:
                raise AppError(409, "SESSION_CONFLICT", "Conversation changed; refresh before continuing")
            if session.latest_run_id:
                parent = food.owned(db, AgentRun, session.latest_run_id, user_id)
        if body.parent_run_id:
            parent = food.owned(db, AgentRun, body.parent_run_id, user_id)
            if parent.session_id:
                session = food.owned(db, AgentSession, parent.session_id, user_id, lock=True)
                if session.latest_run_id != parent.id:
                    raise AppError(409, "SESSION_CONFLICT", "Continue from the latest run")
        if parent:
            if parent.status not in ("completed", "approved", "cancelled"):
                raise AppError(409, "RUN_BUSY", "Finish or cancel previous run")
            messages, summary = compact_context(parent)
            constraints = _conditions(parent.constraints)
            if parent.status == "approved":
                result = parent.result
                operation = result.get("operation_result", {})
                label = {
                    "prepare_inventory": "入库",
                    "prepare_cooking": "记录做饭",
                    "prepare_undo": "撤销做饭",
                    "prepare_meal_log": "记一餐",
                }.get(result.get("action"), "保存方案（尚未记录做饭）")
                name = (operation.get("name") or operation.get("title")
                        or operation.get("recipe", {}).get("name") or "")
                name = "、".join([name, *(row["name"] for row in operation.get("more", ()))])
                messages.append({"role": "assistant", "content": (
                    CONFIRMED + label + ("，" + name if name else "") + "。" + (result.get("note") or ""))})
            elif parent.status == "cancelled" and (left := _not_shelved(db, parent)):
                messages.append({"role": "assistant", "content": left})
        if body.constraints is not None:
            constraints.update(body.constraints.model_dump(mode="json", exclude_unset=True))
        constraints = AgentPlanningInput.model_validate(constraints).model_dump(mode="json")
        if session is None:
            session = AgentSession(user_id=user_id, title=body.message.strip()[:80], version=1)
            db.add(session)
            db.flush()
        else:
            session.version += 1
        session.updated_at = utcnow()
        messages.append({"role": "user", "content": body.message})
        if model_view.size(messages) > model_view.MESSAGE_LIMIT:
            raise AppError(422, "CONTEXT_LIMIT", "Start a new conversation")
        run = AgentRun(user_id=user_id, session_id=session.id, messages=messages,
                       constraints=constraints, context_summary=summary)
        db.add(run)
        db.flush()
        session.latest_run_id = run.id
        record(db, run)
        return view(db, run)

    return food.run_operation(db, user_id, key, "create_run", body.model_dump(mode="json"), action)


def dispatch(db, user_id, name, args, constraints=None, *, current_message=None, memories=(),
             feasibility_probe=False, said=(), records=None, found=(), draft=None, listed=False):
    """(what the tool found, the operation to confirm or None).

    `said` is what the user wrote in this conversation, `records` the cooking history this run has
    read and `found` what the model saw of its other queries: the words and numbers in the model's
    arguments are held against them. `draft` is the arrangement of meals this conversation has worked
    out last, and `listed` whether this run has shown the model the dishes that a wish can be met with."""
    if name not in SCHEMAS:
        return {"error": {"code": "UNKNOWN_TOOL", "why": "没有这个工具，只能用列出的工具。"}}, None
    if name in NUTRITION_TOOLS and not nutrition_report.enabled(db, user_id):
        return {"error": {"code": "NUTRITION_DISABLED", "why": agent_tools.WHY["NUTRITION_DISABLED"]}}, None
    schema, note = SCHEMAS[name], None
    in_words = agent_tools.in_words(name, args)
    try:
        if in_words:
            schema = agent_tools.TOOLS[name][0]
            args, note = agent_tools.resolve(db, user_id, name, args, conditions=constraints or {}, said=said,
                                             records=records, today=shanghai_today(), found=found)
            schema = SCHEMAS[name]
        body = schema.model_validate(args)
        if name == "suggest_memory":
            provider = db.info.get("memory_provider")
            # The model is untrusted. Only a verbatim excerpt from this turn can
            # support a suggestion; the user still has to confirm the proposed mapping.
            quote = body.source_quote
            markers = ("以后", "今后", "长期", "一直", "一向", "平时", "通常", "总是", "从今往后",
                       "我喜欢", "我不喜欢", "我不太喜欢", "我偏爱")
            temporary = ("今天", "今晚", "这次", "这顿", "本次", "暂时")
            target_supported = (any(word in quote for word in METHOD_WORDS.get(body.target, ()))
                                if body.category == "cooking_method" else body.target in quote)
            if (not provider or not provider.enabled or not isinstance(current_message, str)
                    or quote not in current_message or not target_supported
                    or not any(marker in quote for marker in markers)
                    or any(marker in current_message for marker in temporary)):
                return {"error": {"code": "MEMORY_SUGGESTION_UNSUPPORTED",
                                  "why": agent_tools.WHY["MEMORY_SUGGESTION_UNSUPPORTED"]}}, None
            return {"memory_suggestion": body.model_dump(exclude={"source_quote"}),
                    "message": "请在页面核对并确认；尚未保存。"}, None
        if name in agent_actions.SCHEMAS:
            pending = agent_actions.preview(db, user_id, name, body)
            if note:  # What the user has to know besides: other foods of the same request.
                pending["preview"]["note"] = note
            return {"requires_confirmation": True, "preview": pending["preview"]}, pending
        if name == "get_nutrition_status":
            return nutrition_status(db, user_id), None
        if name == "search_foods":
            found = search_foods(body.query, limit=10)
            return {"dataset_version": found["dataset_version"], "foods": [
                {key: item[key] for key in ("id", "name", "aliases", "food_group", "per_100g",
                                            "grams_per_piece", "g_per_ml")}
                for item in found["items"]
            ]}, None
        if name == "get_inventory":
            return inventory(db, user_id, body.query, body.within_days), None
        if name == "get_cooking_history":
            return {"records": [{"id": row.id, "name": row.recipe_snapshot["name"],
                                  "servings": row.servings, "status": row.status,
                                  "created_at": row.created_at.isoformat()}
                                 for row in db.scalars(select(CookingRecord).where(
                                     CookingRecord.user_id == user_id).order_by(
                                         CookingRecord.created_at.desc(), CookingRecord.id).limit(30))]}, None
        if name == "list_recipes":
            result = recipes(db, user_id, body.query)
            if 0 < result.get("matched", 0) <= model_view.RECIPES_IN_FULL:
                result["not_possible"] = not_possible(db, user_id, result["recipes"], constraints)
            return result, None
        if name == "recommend_meal":
            result = recommend(db, user_id, body.as_planning(), memories=memories,
                               _feasibility_probe=feasibility_probe)
            result = result and agent_tools.narrow(result, body.uses, body.ready_only, body.prefer, said)
            if result and not result.get("asked", {}).get("uses_met", True):
                result["asked"]["refused"] = refused(db, user_id, result)
            return result, None
        if name == "plan_meals":
            return agent_schedule.plan(db, user_id, body, conditions=constraints or {}, said=said,
                                       draft=draft, listed=listed), None
        if name == "get_meal_plan":
            return agent_schedule.report(db, user_id, draft), None
        if name == "estimate_purchase":
            return estimate_purchase(db, user_id, body), None
        constraints = freeze_quotes(db, user_id, body.constraints.as_planning())
        result = recommend(db, user_id, constraints)
        candidate = next(
            (c for c in result["candidates"] if c["recipe"]["id"] == str(body.recipe_id)), None
        )
        if candidate is None:
            raise agent_actions.infeasible(db, user_id, result, str(body.recipe_id))
        return {"requires_confirmation": True, "candidate": candidate}, {
            "request": {**body.model_dump(mode="json"), "constraints":
                        quote_snapshot(constraints, candidate["recipe"]).model_dump(mode="json")},
            "state": plans.state(db, user_id, candidate["recipe"], candidate["time_estimate"]),
            "expires_at": int(time.time()) + 900,
        }
    except agent_tools.Ask as exc:
        return {"question": exc.question}, None
    except schedule.CannotArrange as exc:  # Which wish gives way is for the user to say.
        return {"question": exc.why}, None
    except ValidationError as exc:
        shape = schema.model_json_schema()
        allowed = set(shape.get("properties", {}))
        for definition in shape.get("$defs", {}).values():
            allowed.update(definition.get("properties", {}))
        fields = [{
            "location": [part if isinstance(part, int) or part in allowed else "unknown_field"
                         for part in error["loc"]],
            "type": error["type"],
        } for error in exc.errors(include_input=False, include_url=False)[:10]]
        by_id = name in agent_tools.WORDED and not in_words
        return {"error": {"code": "INVALID_TOOL_ARGUMENTS", "fields": fields, "why":
                          agent_tools.WHY["NOT_FOUND"] if by_id else agent_tools.invalid(fields)}}, None
    except AppError as exc:
        return {"error": {"code": exc.code, "message": exc.message, "why": agent_tools.why(exc)}}, None


def inventory(db, user_id, query=None, within_days=None):
    """Every batch and the whole directory, or only the foods the user's word means; with
    `within_days` only what is due from today up to that day, so nobody has to count the dates."""
    batches = food.list_batches(db, user_id)
    items = db.scalars(
        select(Ingredient).where(Ingredient.user_id == user_id).order_by(Ingredient.id)).all()
    result = {}
    if query:
        found = _foods(db, user_id, query, items)
        # No match falls back to everything: another word for the same food is still in there.
        result = {"query": query, "matched": len(found)}
        if found:
            items, ids = found, {i.id for i in found}
            batches = [b for b in batches if b["ingredient_id"] in ids]
    if within_days is not None:
        last = (shanghai_today() + timedelta(days=within_days)).isoformat()
        result["within_days"] = within_days
        batches = [b for b in batches if b["expires_on"] is not None and b["expires_on"] <= last]
    return {**result, "batches": batches,
            "ingredients": [{"id": i.id, "name": i.name, "unit": i.unit,
                             **({"is_staple": True} if i.is_staple else {})} for i in items]}


def _foods(db, user_id, query, items):
    try:
        return [find_food(db, user_id, query)]
    except NameNotFound:
        wanted = food.normalize(query)
        aliased = set(db.scalars(select(IngredientAlias.ingredient_id).where(
            IngredientAlias.user_id == user_id, IngredientAlias.alias.contains(wanted, autoescape=True))))
        # 肉 and 海鲜 stand for several foods, and 新鲜番茄 for one with a word too many.
        return [i for i in items if i.id in aliased or covers(wanted, i.name) or i.name in wanted]


def recipes(db, user_id, query=None):
    """Every recipe, or only those whose name matches; as above, no match returns everything."""
    rows = db.execute(
        select(Recipe.id, Recipe.name).where(Recipe.user_id == user_id).order_by(Recipe.id)).all()
    result, ids = {}, [row.id for row in rows]
    if query:
        try:
            found = [find_recipe(db, user_id, query).id]
        except NameNotFound:
            wanted = food.normalize(query)
            names = {row.id: food.normalize(row.name) for row in rows}
            # The exact dish first, so asking for one is not answered with everything like it.
            found = ([i for i in ids if names[i] == wanted]
                     or [i for i in ids if wanted in names[i] or names[i] in wanted])
        result, ids = {"query": query, "matched": len(found)}, found or ids
    return {**result, "recipes": food.recipe_views(db, user_id, ids)}


def nutrition_status(db, user_id):
    """Today against the targets, the last seven days, and what this meal should still fill."""
    today = shanghai_now().date()
    report = nutrition_report.day_report(db, user_id, today)
    week = nutrition_report.period_summary(db, user_id, 7, today)
    gap = nutrition_fit.meal_gap(db, user_id)
    hidden = {"energy_kcal"} if report["profile"]["hide_energy"] else set()
    return {
        "date": report["date"],
        "focus": [key for key in report["profile"]["focus"] if key not in hidden],
        "hide_energy": report["profile"]["hide_energy"],
        "today": {
            "coverage": report["totals"]["coverage"],
            "meals": [{"meal_slot": m["meal_slot"], "title": m["title"]} for m in report["meals"]],
            "targets": [t for t in report["targets"] if t["key"] not in hidden],
            "missing": report["missing"],
        },
        "last_7_days": {
            "counted_days": week["counted_days"],
            "targets": [t for t in week["targets"] if t["key"] not in hidden],
        },
        "this_meal": nutrition_fit.gap_view(gap) if gap is not None else None,
        "advisory_only": True,
    }


def ruled_out(db, user_id, result):
    """The planner lists a dish it ruled out by id only; explaining one needs its name, and its
    minutes when those are what put it over the limit."""
    rows = {row["recipe_id"]: row["reasons"] for row in result.get("rejected", [])}
    if not rows:
        return {}
    limit = result["constraints"]["max_minutes"]
    return {recipe.id: {"name": recipe.name, **({"minutes": recipe.minutes}
                        if "TIME_LIMIT" in rows[recipe.id] and recipe.minutes > limit else {})}
            for recipe in db.execute(select(Recipe.id, Recipe.name, Recipe.minutes).where(
                Recipe.user_id == user_id, Recipe.id.in_(rows)))}


def refused(db, user_id, result):
    """Why a dish the user wanted, by its name or by a food in it, is not among the candidates."""
    rows, names = {row["recipe_id"]: row for row in result["rejected"]}, ruled_out(db, user_id, result)
    wanted = [recipe for recipe in food.recipe_views(db, user_id, list(names)) if any(agent_tools.meant(
        word, recipe["name"], [line["name"] for line in recipe["ingredients"]]) for word in result["asked"]["uses"])]
    return [recipe["name"] + because(rows[recipe["id"]], names[recipe["id"]], result["constraints"])
            for recipe in wanted[:3]]


def not_possible(db, user_id, looked_up, conditions):
    """What stands in the way of the dishes that were looked up, such as a steamer the user lacks:
    the recipe alone does not say so, and the model then blames whatever is out of stock."""
    result = recommend(db, user_id, AgentPlanningInput.model_validate(conditions or {}).as_planning())
    rows, names = {row["recipe_id"]: row for row in result["rejected"]}, ruled_out(db, user_id, result)
    return [recipe["name"] + because(rows[recipe["id"]], names[recipe["id"]], result["constraints"])
            for recipe in looked_up if recipe["id"] in rows]


def ask(model, messages, definitions):
    """The reply, and what the transport reports about it; a scripted model reports nothing."""
    detailed = getattr(model, "complete_with_metadata", None)
    if detailed is None:
        return model.complete(messages, definitions), {}
    completion = detailed(messages, definitions)
    return completion.message, completion.metadata


def spend(run, metadata):
    """Keep who answered and at what cost. A failed or abandoned attempt was paid for as well."""
    usage = metadata.get("usage") or {}
    run.prompt_version = PROMPT_VERSION
    run.model_name = str(metadata.get("model") or run.model_name or "")[:120]
    run.prompt_tokens = (run.prompt_tokens or 0) + (usage.get("prompt_tokens") or 0)
    run.completion_tokens = (run.completion_tokens or 0) + (usage.get("completion_tokens") or 0)


def advance(db, user_id, run_id, model):
    run = food.owned(db, AgentRun, run_id, user_id, lock=True)
    if run.status != "ready":
        raise AppError(409, "RUN_NOT_READY", "Run is not ready to advance")
    full = model_view.size(model_view.fit(run.messages)) > model_view.MESSAGE_LIMIT
    if run.steps >= MAX_STEPS or full:
        run.status = "failed"
        run.result = {"error": {"code": "CONTEXT_LIMIT" if run.steps < MAX_STEPS else "STEP_LIMIT"}}
        record(db, run)
        db.commit()
        return view(db, run)
    lease = str(uuid4())
    run.lease = lease
    run.lease_until = int(time.time()) + 120
    run.status = "running"
    run.steps += 1  # Count every model attempt, including transport/protocol failures.
    messages = list(run.messages)
    events = _events(db, run)
    request = _request(run, messages, events, agent_schedule.arranged(
        db, user_id, agent_schedule.last_draft(db, run, events)))
    record(db, run)
    db.commit()  # Never hold a database lock during a network request.
    metadata = {}
    try:
        provider = db.info.get("memory_provider")
        memory_enabled = bool(provider and provider.enabled)
        nutrition_enabled = nutrition_report.enabled(db, user_id)
        db.rollback()  # The read above must not hold a transaction open during the model call.
        response, metadata = ask(
            model, [{"role": "system", "content": system(memory_enabled, nutrition_enabled)}, *request],
            tools(memory_enabled, nutrition_enabled))
        text, call = _reply(response)  # Checked before anything of it is recorded or executed.
        db.scalar(select(User).where(User.id == user_id).with_for_update())
        db.expire_all()
        run = food.owned(db, AgentRun, run_id, user_id, lock=True)
        if run.status != "running" or run.lease != lease:
            spend(run, metadata)
            db.commit()
            return view(db, run)
        events, said = _events(db, run), _said(run, messages)
        if call is None:
            _finish(db, run, messages, events, said, text)
        else:
            call_id, name, raw = call
            started = time.monotonic()
            try:
                supplied = json.loads(raw)
            except ValueError:
                supplied = None
            args, pending, notice = {}, None, {}
            if not isinstance(supplied, dict):
                result = {"error": {"code": "INVALID_TOOL_ARGUMENTS", "why": agent_tools.invalid(())}}
            else:
                # Merge only explicitly supplied fields, so feedback preserves other constraints.
                heard = agent_tools.as_said(name, supplied, said)
                # Without a word about it the model sends the same call again and again.
                notice = {} if heard == supplied else {"提醒": agent_tools.NOT_TIMED}
                supplied = heard
                conditions = _conditions(run.constraints)
                args = agent_tools.with_conditions(name, supplied, conditions)
                probe = name == "recommend_meal" and memory_enabled
                known = {"current_message": said[-1] if said else "", "said": said, "records": _history(events),
                         "found": [m["content"] for m in messages if m.get("role") == "tool"]}
                if name in ("plan_meals", "get_meal_plan"):
                    known |= {"draft": agent_schedule.last_draft(db, run, events), "listed": any(
                        event.tool == "plan_meals" and "choices" in event.result for event in events)}
                result, pending = dispatch(db, user_id, name, args, conditions, feasibility_probe=probe, **known)
                if probe and result is None:
                    # The first, read-only dispatch proves a candidate exists using the
                    # same rules. Release locks before remote I/O, then recheck the lease
                    # and recompute: data can change while memory is being fetched.
                    db.rollback()
                    memories = read_memories(db, user_id)
                    db.scalar(select(User).where(User.id == user_id).with_for_update())
                    db.expire_all()
                    run = food.owned(db, AgentRun, run_id, user_id, lock=True)
                    if run.status != "running" or run.lease != lease:
                        spend(run, metadata)
                        db.commit()
                        return view(db, run)
                    conditions = _conditions(run.constraints)
                    args = agent_tools.with_conditions(name, supplied, conditions)
                    # As before, tool execution time excludes the remote lookup.
                    started = time.monotonic()
                    result, pending = dispatch(db, user_id, name, args, conditions, memories=memories, **known)
                if name in ("recommend_meal", "propose_plan") and not {"error", "question"} & set(result):
                    run.constraints = AgentPlanningInput.model_validate(
                        agent_tools.conditions(name, args, conditions)).model_dump(mode="json")
            # Store only validated arguments, not arbitrary rejected payloads.
            _log(db, run, name, args if "error" not in result else {}, result, started)
            run.messages = [
                *messages,
                {"role": "assistant", "content": text or None, "tool_calls": [
                    {"id": call_id, "type": "function", "function": {"name": name, "arguments": raw}}]},
                # The full result is in ToolExecution; the model reads a shorter one.
                {"role": "tool", "tool_call_id": call_id, "content": json.dumps({
                    **notice, **model_view.for_model(name, result, rejected=ruled_out(db, user_id, result),
                                                     message=said[-1] if said else "")}, ensure_ascii=False)},
            ]
            run.pending = pending or {}
            run.status = "awaiting_confirmation" if pending else "ready"
            if "question" in result:  # Only the user can go on from here.
                run.messages = [*run.messages, {"role": "assistant", "content": result["question"]}]
                run.status = "completed"
                run.result = {"message": result["question"], "source_step": run.steps}
            elif name == "plan_meals" and "schedule" in result:
                # The card shows the arrangement, and the sentence above it is written from it.
                told = schedule_text.reply(result["schedule"], result.get("again", False))
                run.messages = [*run.messages, {"role": "assistant", "content": told["message"]}]
                run.status = "completed"
                run.result = {**told, "source_step": run.steps, "response_source": schedule_text.SOURCE}
        run.lease = ""
        run.lease_until = 0
        spend(run, metadata)
        record(db, run)
        db.commit()
        return view(db, run)
    except Exception as exc:
        if not isinstance(exc, (AppError, MalformedReply)):
            # A defect of this application, which the user sees as a failed reply like any other.
            logger.exception("Agent run %s failed", run_id)
        db.rollback()
        db.expire_all()
        run = food.owned(db, AgentRun, run_id, user_id, lock=True)
        spend(run, getattr(exc, "metadata", None) or metadata)
        if run.lease == lease and run.status == "running":
            run.lease = ""
            if _malformed(exc) and _may_correct(run, _events(db, run), "INVALID_RESPONSE"):
                _hold_back(db, run, "INVALID_RESPONSE", FORMAT_NOTE)
            else:
                run.status = "failed"
                run.result = {
                    "error": {"code": exc.code if isinstance(exc, AppError) else "MODEL_PROTOCOL_ERROR"}
                }
            record(db, run)
        db.commit()
        return view(db, run)


def _reply(response):
    """(text, None) for an answer, or (text, (call id, tool name, raw arguments)) for one tool call."""
    if not isinstance(response, dict):
        raise MalformedReply("Invalid message")
    calls, text = response.get("tool_calls") or [], response.get("content") or ""
    if not isinstance(calls, list) or len(calls) > 1:
        raise MalformedReply("Only one tool call is allowed")
    if not isinstance(text, str) or len(text) > 12000:
        raise MalformedReply("Invalid content")
    if not calls:
        if not text.strip():
            raise MalformedReply("Empty model response")
        return text, None
    try:
        call_id, name, raw = calls[0]["id"], calls[0]["function"]["name"], calls[0]["function"]["arguments"]
    except (KeyError, TypeError) as exc:
        raise MalformedReply("Invalid function call") from exc
    if (not isinstance(name, str) or len(name) > 80 or not isinstance(raw, str) or len(raw) > 12000
            or not isinstance(call_id, str) or not 1 <= len(call_id) <= 200):
        raise MalformedReply("Invalid function call")
    return text, (call_id, name, raw)


def _malformed(exc):
    return isinstance(exc, MalformedReply) or (
        isinstance(exc, ModelCallError) and exc.metadata.get("diagnostic") == "invalid_response")


def _events(db, run):
    return db.scalars(select(ToolExecution).where(
        ToolExecution.run_id == run.id, ToolExecution.user_id == run.user_id,
    ).order_by(ToolExecution.step)).all()


def _history(events):
    """The cooking records this run has read, which a number from the model refers to."""
    return next((event.result["records"] for event in reversed(events)
                 if event.tool == "get_cooking_history" and "records" in event.result), None)


def _earlier(run, messages):
    """How many of the messages are the envelope that carries the earlier conversation."""
    return int(bool(run.context_summary and messages and _matches_history(messages[0], run.context_summary)))


def _said(run, messages):
    """What the user wrote in this conversation, oldest first."""
    earlier = (run.context_summary or {}).get("excerpts", [])
    return [m["content"] for m in [*earlier, *messages[_earlier(run, messages):]]
            if m.get("role") == "user" and isinstance(m.get("content"), str)]


def _request(run, messages, events, arranged=""):
    """What the model reads after its rules: the day and the settled conditions, the conversation,
    this run's tool results, and what was wrong with an answer that was just held back."""
    context = {"role": "user", "content": model_view.situation(
        _conditions(run.constraints), shanghai_today(), arranged)}
    if _earlier(run, messages):
        messages = [{"role": "user", "content": model_view.transcript(run.context_summary["excerpts"])},
                    *messages[1:]]
    note = []
    if events and events[-1].tool == ANSWER:
        held = events[-1].result
        note = [{"role": "assistant", "content": held["withheld"]}] if held["withheld"] else []
        note.append({"role": "user", "content": "【系统提示，不是用户说的】" + held["error"]["why"]})
    return [context, *model_view.fit(messages), *note]


def _log(db, run, tool, arguments, result, started):
    db.add(ToolExecution(user_id=run.user_id, run_id=run.id, step=run.steps, tool=tool, arguments=arguments,
                         result=result, elapsed_ms=int((time.monotonic() - started) * 1000)))


def _may_correct(run, events, code):
    held = sum(event.tool == ANSWER and event.result["error"]["code"] == code for event in events)
    return held < CORRECTIONS.get(code, 1) and run.steps < MAX_STEPS


def _hold_back(db, run, code, why, text=""):
    """The user never sees this answer. The next step tells the model what was wrong with it."""
    _log(db, run, ANSWER, {}, {"error": {"code": code, "why": why}, "withheld": text}, time.monotonic())
    run.status = "ready"


def _finish(db, run, messages, events, said, text):
    """Show the answer, unless it has to be corrected first."""
    done = [event for event in events if event.tool != ANSWER and "error" not in event.result]
    known = [*said, model_view.settled(_conditions(run.constraints))]  # Conditions may come from the page.
    stock = next((event.result for event in reversed(done) if event.tool == "get_inventory"), {})
    told = any((event.result.get("error") or {}).get("code") in ("INSUFFICIENT_STOCK", "PLAN_INFEASIBLE")
               for event in events if event.tool != ANSWER)
    problem = answer_gate.problem(text, looked_up=bool(done), told=told, said=known, stock=stock, confirmed=any(
        str(m.get("content") or "").startswith(CONFIRMED)
        for m in [*(run.context_summary or {}).get("excerpts", []), *messages]))
    if problem and _may_correct(run, events, problem.code):
        return _hold_back(db, run, problem.code, problem.note, text)
    final = {"message": text}
    # A price that turned out to be unknown adds nothing to the recommendation before it.
    latest = next((event for event in reversed(events) if event.tool != ANSWER and not (
        event.tool == "estimate_purchase" and event.result.get("price_status") in ("unknown", "stale"))), None)
    if latest and latest.tool == "recommend_meal" and "error" not in latest.result:
        # Stock read earlier in this run is evidence too, so "还有4个鸡蛋" may be repeated.
        final = {**recommendation_response.render(
            latest.result, text, message=said[-1] if said else "",
            rejected=ruled_out(db, run.user_id, latest.result),
            foods=db.scalars(select(Ingredient.name).where(Ingredient.user_id == run.user_id)).all(),
            batches=stock.get("batches", ())),
            "model_message": text, "source_step": latest.step}
    elif latest and latest.tool == "suggest_memory" and "memory_suggestion" in latest.result:
        # Do not surface an untrusted model claim that a suggestion was saved.
        final = {"message": "已提出长期偏好建议，请在页面核对并确认保存；目前尚未保存。",
                 "source_step": latest.step}
    run.messages = [*messages, {"role": "assistant", "content": final["message"]}]
    run.status = "completed"
    run.result = final


def mark(db, user_id, run_id, body):
    """Remember that the user found an answer wrong, or that they took it back.

    Nothing else changes: the mark is read later, to turn real mistakes into exam questions."""
    run = food.owned(db, AgentRun, run_id, user_id, lock=True)
    if run.status in ("ready", "running"):
        raise AppError(409, "RUN_BUSY", "Wait for the answer before marking it")
    run.wrong_note = body.note.strip() if body.wrong else None
    db.commit()
    return view(db, run)


def transition(db, user_id, key, run_id, action_name):
    def action(op):
        run = food.owned(db, AgentRun, run_id, user_id, lock=True)
        if action_name == "approve":
            if run.status == "approved":
                return view(db, run)
            if run.status != "awaiting_confirmation":
                raise AppError(409, "RUN_NOT_PENDING", "No pending proposal")
            if run.pending.get("expires_at") and int(time.time()) > run.pending["expires_at"]:
                raise AppError(409, "CONFIRMATION_EXPIRED", "Confirmation expired; prepare the action again")
            if run.pending.get("kind") in agent_actions.SCHEMAS:
                result = agent_actions.approve(db, user_id, key, run.pending, op)
                note = run.pending["preview"].get("note")
                run.result = {"action": run.pending["kind"], "operation_result": result,
                              **({"note": note} if note else {})}
                run.status = "approved"
                run.pending = {}
                record(db, run)
                db.flush()
                return view(db, run)
            proposal = PlanInput.model_validate(run.pending["request"])
            current_recipe = food.recipe_view(db, user_id, proposal.recipe_id)
            # The proposal was built for one serving count, and that is the count the new sample
            # set has to be read against; a run prepared before this estimate existed falls back.
            servings = run.pending["state"].get("time_estimate", {}).get(
                "servings", current_recipe["servings"])
            if run.pending["state"] != plans.state(
                db, user_id, current_recipe,
                personal_time.effective(db, user_id, current_recipe, servings)
            ):
                raise AppError(
                    409, "PLAN_STALE", "Proposal changed; cancel and request a new proposal"
                )
            result = plans.save(db, user_id, key, proposal, within_operation=True)
            run.result = {"plan_id": result["id"], "version": result["version"]}
            run.status = "approved"
            run.pending = {}
        elif action_name == "cancel":
            if run.status in ("approved", "completed"):
                raise AppError(409, "RUN_FINISHED", "Run has already finished")
            run.status = "cancelled"
            run.pending = {}
            run.lease = ""
        else:
            if run.status == "running" and run.lease_until > int(time.time()):
                raise AppError(409, "RUN_BUSY", "Worker lease has not expired")
            if run.status not in ("failed", "running"):
                raise AppError(409, "RUN_NOT_RETRYABLE", "Run cannot be retried")
            run.status = "ready"
            run.lease = ""
            run.result = {}
        record(db, run)
        return view(db, run)

    return food.run_operation(
        db, user_id, key, "agent_" + action_name, {"run_id": str(run_id)}, action
    )
