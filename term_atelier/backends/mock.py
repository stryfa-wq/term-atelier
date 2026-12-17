"""Offline demo backend.

It is NOT a translator.  It substitutes known terms and corrections and a
small set of common support phrases so the whole workflow (learning, review,
translation, guards, plugins) can be exercised without a model or network.
The UI labels results from this backend as 演示模式.
"""

from __future__ import annotations

import re

from .base import BackendError

_CJK = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")

# Small phrase table for readable demo sentences.  Longest first.
_PHRASES: list[tuple[str, str]] = [
    ("请联系系统管理员", "Please contact your system administrator"),
    ("请检查网络连接", "Please check the network connection"),
    ("请稍后重试", "Please try again later"),
    ("无法保存", "Unable to save"),
    ("无法删除", "Unable to delete"),
    ("无法提交", "Unable to submit"),
    ("无法反审核", "Unable to unapprove"),
    ("反审核失败", "Unapprove failed"),
    ("审核失败", "Approval failed"),
    ("提交失败", "Submission failed"),
    ("保存失败", "Save failed"),
    ("操作失败", "Operation failed"),
    ("系统错误", "System error"),
    ("权限不足", "Insufficient permissions"),
    ("请检查", "Please check"),
    ("已经存在", "already exists"),
    ("不存在", "does not exist"),
    ("已启用", "is enabled"),
    ("已禁用", "is disabled"),
    ("已经审核", "has been approved"),
    ("已经提交", "has been submitted"),
    ("请", "please"),
    ("失败", "failed"),
    ("成功", "succeeded"),
    ("错误", "error"),
    ("系统", "system"),
    ("客户", "customer"),
    ("管理员", "administrator"),
    ("用户", "user"),
    ("组织", "organization"),
    ("数据", "data"),
    ("接口", "interface"),
    ("报表", "report"),
    ("字段", "field"),
    ("页面", "page"),
    ("菜单", "menu"),
    ("按钮", "button"),
    ("权限", "permission"),
    ("角色", "role"),
    ("消息", "message"),
    ("配置", "configuration"),
    ("版本", "version"),
    ("升级", "upgrade"),
    ("数据库", "database"),
    ("服务器", "server"),
    ("日志", "log"),
    ("订单", "order"),
    ("单据", "document"),
    ("凭证", "voucher"),
    ("库存", "inventory"),
    ("物料", "material"),
    ("供应商", "supplier"),
    ("客户", "customer"),
    ("采购", "purchase"),
    ("销售", "sales"),
    ("生产", "production"),
    ("财务", "finance"),
    ("会计", "accounting"),
    ("成本", "cost"),
    ("预算", "budget"),
    ("结算", "settlement"),
    ("发票", "invoice"),
    ("合同", "contract"),
    ("流程", "process"),
    ("审批", "approval"),
    ("工作流", "workflow"),
    ("基础资料", "master data"),
    ("参数", "parameter"),
    ("中", "in"),
    ("的", " "),
    ("和", " and "),
    ("与", " and "),
    ("或", " or "),
    ("，", ", "),
    ("。", ". "),
    ("：", ": "),
    ("、", ", "),
    ("；", "; "),
    ("（", " ("),
    ("）", ") "),
]


class MockBackend:
    name = "mock"
    model = "demo"

    def __init__(self, store=None) -> None:
        self.store = store

    def complete(self, messages: list[dict[str, str]], **kwargs) -> str:
        source = kwargs.get("source_text")
        target_lang = kwargs.get("target_lang", "en")
        if source is None:
            # Fallback: last user message is the source text.
            user = next((m["content"] for m in reversed(messages) if m.get("role") == "user"), "")
            source = user
        if not source or not source.strip():
            raise BackendError("源文本为空。")
        if target_lang != "en":
            # The demo backend only has an English table; return a marker plus
            # any term substitutions the orchestrator already knows about.
            return self._apply_terms(source, kwargs) + f" [demo: {target_lang} translation unavailable offline]"
        return self._translate_en(source, kwargs)

    def _apply_terms(self, text: str, kwargs) -> str:
        result = text
        for term in kwargs.get("term_hits") or []:
            if term.target_lang != "en":
                continue
            result = _replace_form(result, term.source_term, term.target_term)
        for correction in kwargs.get("memory_hits") or []:
            result = _replace_form(result, correction.source_span, correction.accepted)
        return result

    def _translate_en(self, source: str, kwargs) -> str:
        # Be explicit up front: this is a term-substitution demo, not a real
        # translation.  A prefix cannot be overlooked the way a trailing note
        # can, so nobody mistakes half-translated text for a real result.
        demo_notice = "⚠演示替换 "
        result = source
        # Known terms and accepted corrections take priority.
        for term in sorted(
            kwargs.get("term_hits") or [],
            key=lambda item: len(item.source_term),
            reverse=True,
        ):
            if term.target_lang == "en":
                result = _replace_form(result, term.source_term, term.target_term)
        for correction in sorted(
            kwargs.get("memory_hits") or [],
            key=lambda item: len(item.source_span),
            reverse=True,
        ):
            result = _replace_form(result, correction.source_span, correction.accepted)
        for zh, en in _PHRASES:
            if zh in result:
                result = result.replace(zh, en)
        if _CJK.search(result):
            # Leave untranslated characters visible rather than inventing words.
            result = demo_notice + result
        result = re.sub(r"\s+", " ", result).strip()
        result = re.sub(r"\s+([,.;:!?])", r"\1", result)
        return result


def _replace_form(text: str, form: str, replacement: str) -> str:
    """Case-insensitive replace of a literal form, tolerant of ASCII case.

    Padding with spaces keeps English words separated from adjacent Chinese
    characters; the caller collapses whitespace and trims around punctuation.
    """
    if not form:
        return text
    return re.sub(re.escape(form), lambda _m: f" {replacement} ", text, flags=re.IGNORECASE)
