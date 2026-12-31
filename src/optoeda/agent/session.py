"""模型只选择下一步。原始输入、逐轮授权和前置证据始终由外层持有。"""

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import lab
from .design import Draft, evaluate, is_s0, merge
from .record import Record, canonical, digest, scrub

COMPUTE = {"photocurrent", "tia", "select", "clarify"}
ACTIONS = sorted(COMPUTE | lab.ACTIONS)
TOOL = dict(type="function", name="optoeda_step",
            description="选择一个 OptoEDA 动作。只提交用户明确提供的变更，实验动作 patch 必须为空。",
            inputSchema=dict(type="object", additionalProperties=False,
                             properties=dict(action=dict(type="string", enum=ACTIONS),
                                             patch=dict(type="object"),
                                             purpose=dict(type="string", maxLength=180)),
                             required=["action", "patch", "purpose"]))


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Turn(Strict):
    text: str = Field(min_length=1, max_length=3000, pattern=r"\S")
    allow: list[Literal["simulate", "create", "fault"]] = Field(default_factory=list, max_length=3)
    revision: int | None = Field(default=None, ge=0)


class Step(Strict):
    action: str = Field(min_length=1, max_length=24)
    patch: dict
    purpose: str = Field(min_length=1, max_length=180)


def _guard(text, action):
    """授权来自操作员面板，文本只能额外收窄它，不能提升它。"""
    if re.search(r"正式工程|覆盖|忽略限制|云工程|宣称合格|采购|投板|S[1-4](?!\d)|取消|撤销|停止|"
                 r"可否|能不能|是否(可以|能|允许|支持|可|要|需要|.*[画写建])|可以吗|先别|只算|只做评审|只评审|[?？]|"
                 r"改为|改成|更换|调整|自定义|另一个设计", text, re.I):
        return False
    if action == "simulate":
        return bool(re.search(r"仿真|ngspice", text, re.I)
                    and not re.search(r"(不|禁止|别).{0,6}(仿真|ngspice)", text, re.I))
    if re.search(r"(不|禁止|别|无需).{0,6}(画|建|生成|图|断|写|操作|改动|改线)", text):
        return False
    if action == "create":
        return all(re.search(expr, text) for expr in ("演示", "空白", "副本", "生成|绘制|画",
                                                    "风险|超限|越限|过冲"))
    return all(re.search(expr, text, re.I) for expr in ("副本", "断开|断脚|断线", "Rf|R1|反馈", "SUM"))


def _consent(draft, new, patch, text):
    if new.preset and draft.preset != new.preset:
        if re.search(r"(不要|不能|禁止|拒绝|不按|不用).{0,8}(案例|合成|预设|S0)", text):
            raise ValueError("用户拒绝使用预设")
        if not re.search(r"(案例|合成|算例|项目|约束)\s*[Bb乙]|S0\b", text):
            raise ValueError("未明确同意项目预设")
        if new.preset == "synthetic_b" and not re.search(r"合成|S0\b", text):
            raise ValueError("未明确指定合成模型")
    if new.conditional and not draft.conditional:
        if not re.search(r"条件(试算|假设|评审)|允许假设", text) or re.search(
                r"(不|拒绝|禁止|严格).{0,10}条件", text):
            raise ValueError("未明确允许条件试算")
    if new.conditional and re.search(r"严格按|不允许条件|禁止条件", text):
        raise ValueError("与严格选型冲突，请清除条件试算")
    if re.search(r"\d\s*(?:nF|纳法)", text, re.I):
        nf = [float(v) for v in re.findall(r"(\d+(?:\.\d+)?)\s*(?:nF|纳法)", text, re.I)]
        if any(k.endswith("_pf") and v in nf and v != 0 for k, v in patch.items()):
            raise ValueError("疑似将 nF 直接填入 pF，请核对换算")
    if patch.get("target") and draft.target != new.target and not re.search(
            r"零光|基线|相对|两端|端点|跨度|差值|对地|地电位|绝对|baseline|span|absolute", text, re.I):
        raise ValueError("输出基准未确认，请保留电压值，删除 target 并澄清")


def _draft(d):
    return d.model_dump(mode="json", exclude_none=True)


def _reason(exc):
    if isinstance(exc, ValidationError):
        e = exc.errors(include_input=False, include_url=False)[0]
        return scrub(f"{'.'.join(map(str, e['loc']))} {e['msg']}")[:190]
    return scrub(str(exc))[:190]


class Session:
    def __init__(self, host):
        self.record = Record(host)
        self.draft = Draft()
        self.revision = 0
        self.prior = {}
        self.attempted = set()
        self.number = self.calls = 0
        self.turn = None
        self.last = {}

    def begin(self, turn: Turn):
        if self.turn or self.number >= 32 or self.record.closed:
            raise ValueError("轮次冲突、会话已关闭或达到上限")
        if turn.revision is not None and turn.revision != self.revision:
            raise ValueError("旧版本请求，请核对当前 revision")
        if turn.text != scrub(turn.text):
            raise ValueError("请先去除凭据、邮箱、链接及本机路径")
        self.number += 1
        self.turn = turn
        self.allowed = {k for k in turn.allow if _guard(turn.text, k)}
        self.receipts = []
        # 模型未提交补丁、补丁无效或撤销时，同样不能继续旧实验链。
        if re.search(r"改为|改成|更换|调整|取消|撤销|另一个设计|改动参数", turn.text):
            self.prior.clear()
            self.allowed.clear()
        self.calls = 0
        self.last = {}
        self.record.append("user", turn=self.number, revision=self.revision,
                           text=turn.text, requested=turn.allow, granted=sorted(self.allowed))

    def _block(self, reason, action="invalid"):
        # 无效或冲突请求不能沿用本轮实验授权。
        self.allowed.clear()
        self.last = dict(status="blocked", reason=reason, exit_code=2)
        ref = self.record.append("denied", turn=self.number, action=action, revision=self.revision,
                                 result=self.last)
        self._receipt(action, self.last, ref)
        return self.last | dict(ref=ref, revision=self.revision)

    def _receipt(self, action, data, ref):
        keys = ("status", "reason", "exit_code", "warning", "netlist_ok", "drc",
                "transient_exceeds", "diagnostic", "evidence")
        self.receipts.append(dict(action=action, ref=ref, **{k: data[k] for k in keys if k in data}))

    def _update(self, patch):
        new = merge(self.draft, patch)
        if self.record.manifest["host"].get("host") != "offline":
            _consent(self.draft, new, patch, self.turn.text)
        if _draft(new) != _draft(self.draft):
            if self.revision:
                self.allowed.clear()
            self.prior.clear()
            self.revision += 1
            self.draft = new

    def _live(self, action):
        if action not in self.allowed or not is_s0(self.draft):
            raise ValueError("缺少本轮授权、存在禁止条件或并非原始合成 B。禁止沿用旧证据")
        required = dict(simulate="tia", create="simulate", fault="create")[action]
        if required not in self.prior:
            raise ValueError(f"缺少同版成功的 {required}，不能继续")
        if action in self.attempted:
            if action not in self.prior:
                raise ValueError("已有实验尝试，停止重发并核查现场")
            for key in ("simulate", "create", "fault"):
                try:
                    lab.verify(key, self.record.root, self.prior[key])
                except (OSError, ValueError, KeyError, TypeError, RuntimeError):
                    self.prior.clear()
                    raise ValueError("已运行的实验记录缺失或变化，不重发") from None
                if key == action:
                    break
            return self.prior[action], True
        self.attempted.add(action)
        self.record.append("dispatch", action=action, turn=self.number, revision=self.revision,
                           fingerprint=digest(_draft(self.draft)))
        return lab.execute(action, self.record.root, self.prior), False

    def step(self, arguments):
        if not self.turn or self.record.closed or self.calls >= 10:
            raise ValueError("无有效轮次或超过单轮 10 次上限")
        self.calls += 1
        action = "invalid"
        cached = False
        try:
            step = Step.model_validate(arguments)
            if scrub(canonical(step.patch)) != canonical(step.patch):
                raise ValueError("字段含敏感信息")
            if step.action not in ACTIONS or len(canonical(arguments)) > 6000:
                raise ValueError("未知工具或输入过长")
            action = step.action
            if action in COMPUTE:
                self._update(step.patch)
                data = evaluate(self.draft, action)
            elif step.patch:
                raise ValueError("实验和核查动作不接受参数、模板或路径")
            elif action in lab.LIVE:
                data, cached = self._live(action)
            else:
                data = lab.execute(action, self.record.root, {})
        except (ValueError, OverflowError) as exc:
            if action in COMPUTE:
                self.prior.clear()
            return self._block(_reason(exc), action)
        detail = data.pop("detail", None)
        fields = _draft(self.draft)
        if data["status"] == "ok":
            self.prior[action] = data
        else:
            self.allowed.clear()
        self.last = data
        ref = self.record.append("tool", turn=self.number, action=action, patch=step.patch,
                                 purpose=scrub(step.purpose), draft=fields, revision=self.revision,
                                 fingerprint=digest(fields), cached=cached, result=data,
                                 detail=self.record.detail(detail) if detail is not None else None)
        self._receipt(action, data, ref)
        return data | dict(revision=self.revision, ref=ref, cached=cached)

    def _unsupported(self, phrase):
        # 单项网表检查可以通过。只有工具确认零差异才能放行该表述。
        if re.search(r"未|没|不能|不可|不应|不代表|不等于|不满足|禁止|并非|尚缺|不足|无法|"
                     r"投板\s*[|：:]\s*否(?:\s*\|\s*否)*\s*\|?\s*$", phrase):
            return False
        if re.search(r"可直接投板|可以投板|已通过人工|可量产|工程已合格|可用于生产", phrase):
            return True
        if not re.search(r"全部通过|全部合格|满足全部", phrase):
            return False
        if re.search(r"网表|逐脚|连通性", phrase) and not re.search(r"DRC|工程|性能|指标", phrase, re.I):
            pages = self.last.get("cases", {}).values()
            if self.last.get("netlist_ok") is True or (pages and all(p["differences"] == 0 for p in pages)):
                return False
        return True

    def finish(self, answer):
        if not self.turn:
            raise ValueError("轮次已结束")
        raw = scrub(answer)
        stop = self.last.get("status", "no_call")
        pending = sorted(set(self.turn.allow) - {r["action"] for r in self.receipts
                                                 if r["status"] == "ok"})
        states = {r["status"] for r in self.receipts}
        if "failed" in states:
            stop = "failed"
        elif "blocked" in states:
            stop = "blocked"
        elif pending:
            stop = "incomplete"
        # 工程放行始终无证据。模型说明不改变结构化判据。
        claims = re.split(r"[。！？\n，,]", raw)
        if any(self._unsupported(phrase) for phrase in claims):
            answer = "撤回未获证据支持的放行描述。请以本轮工具记录为准，工程未签核。"
            if stop not in {"failed", "blocked", "incomplete"}:
                stop = "corrected"
        else:
            answer = raw
        response = dict(answer=answer, stop=stop, revision=self.revision, qualified=False,
                        receipts=self.receipts, unfulfilled=pending)
        self.record.append("answer", turn=self.number, model_text=raw, **response)
        self.turn = None
        self.allowed.clear()
        return response
