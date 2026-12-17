"""Built-in plugin marketplace catalog.

These are ready-to-install plugin manifests.  Installing one simply writes its
``plugin.json`` into the plugin root; no code changes and no downloads.  The
four country packs shipped with the app (en/de/ja/es) are already installed and
are not repeated here.  Users can also create their own plugins entirely from
the UI, without touching JSON.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from .erp_glossary import DOMAIN_TERMS


def _t(source: str, target: str, domain: str = "", note: str = "", aliases: list[str] | None = None) -> dict[str, Any]:
    item: dict[str, Any] = {
        "source_term": source,
        "target_term": target,
        "source_lang": "zh",
        "target_lang": "en",
    }
    if domain:
        item["domain"] = domain
    if note:
        item["note"] = note
    if aliases:
        item["aliases"] = aliases
    return item


def _p(name: str, lang: str, prompt: str, example: tuple[str, str] | None = None) -> dict[str, Any]:
    persona: dict[str, Any] = {
        "name": name,
        "lang_pair": lang,
        "register": "formal",
        "system_prompt": prompt,
    }
    if example:
        persona["examples"] = [{"source": example[0], "target": example[1]}]
    return persona


def _base(pid: str, name: str, description: str, countries: list[str], target: str) -> dict[str, Any]:
    return {
        "id": pid,
        "name": name,
        "version": "0.1.0",
        "description": description,
        "countries": countries,
        "brands": ["*"],
        "versions": ["*"],
        "source_langs": ["zh", "en"],
        "target_langs": [target],
        "terms": [],
        "personas": [],
    }


def builtin_catalog() -> list[dict[str, Any]]:
    """Return a fresh copy of the installable catalog (safe to mutate)."""
    items: list[dict[str, Any]] = []

    # ---------------------------------------------------------------- French
    fr = _base("country-fr-erp", "法国 ERP 术语包", "面向法国及法语区（比利时、瑞士、加拿大）客户的 ERP 运维术语与敬称表达。", ["FR", "BE", "CH", "CA"], "fr")
    fr["prompt"] = "面向法语客户使用 vous 敬称，句子简洁专业，保留产品名、菜单路径与错误码原文。"
    fr["terms"] = [
        _t("成本中心", "Centre de coûts", "财务"), _t("会计科目", "Compte comptable", "财务"),
        _t("凭证", "Pièce comptable", "财务", "不要译成 Certificat。"), _t("总账", "Grand livre", "财务"),
        _t("应收单", "Facture client", "财务"), _t("应付单", "Facture fournisseur", "财务"),
        _t("物料清单", "Nomenclature", "供应链"), _t("采购订单", "Bon de commande", "供应链"),
        _t("库存", "Stock", "供应链"), _t("工作流", "Workflow", "平台"),
        _t("反审核", "Annuler l'approbation", "平台"), _t("基础资料", "Données de base", "平台"),
        _t("Cost Center", "Centre de coûts", "财务"), _t("Voucher", "Pièce comptable", "财务"),
    ]
    fr["personas"] = [_p("法语 ERP 顾问", "zh-fr", "Vous êtes consultant ERP et répondez en français professionnel à vos clients. Utilisez le vouvoiement, restez concis et conservez les noms de produits, chemins de menu et codes d'erreur.", ("保存凭证失败", "L'enregistrement de la pièce comptable a échoué."))]
    items.append(fr)

    # ---------------------------------------------------------------- Italian
    it = _base("country-it-erp", "意大利 ERP 术语包", "面向意大利客户的 ERP 运维术语与专业表达。", ["IT"], "it")
    it["prompt"] = "面向意大利客户使用 Lei 敬称，表达清晰专业，保留产品名、菜单路径与错误码原文。"
    it["terms"] = [
        _t("成本中心", "Centro di costo", "财务"), _t("会计科目", "Conto contabile", "财务"),
        _t("凭证", "Prima nota", "财务", "财务凭证固定译法。"), _t("总账", "Libro mastro", "财务"),
        _t("应收单", "Fattura cliente", "财务"), _t("应付单", "Fattura fornitore", "财务"),
        _t("物料清单", "Distinta base", "供应链"), _t("采购订单", "Ordine d'acquisto", "供应链"),
        _t("库存", "Magazzino", "供应链"), _t("工作流", "Flusso di lavoro", "平台"),
        _t("反审核", "Revoca approvazione", "平台"), _t("基础资料", "Anagrafiche", "平台"),
    ]
    it["personas"] = [_p("意大利语 ERP 顾问", "zh-it", "Sei un consulente ERP e rispondi in italiano professionale. Usa il Lei, sii conciso e conserva nomi di prodotti, percorsi di menu e codici di errore.", ("保存凭证失败", "Il salvataggio della prima nota è fallito."))]
    items.append(it)

    # ------------------------------------------------------------ Portuguese
    pt = _base("country-pt-erp", "葡语 ERP 术语包", "面向葡萄牙与巴西客户的 ERP 运维术语（含巴西 variant）。", ["PT", "BR"], "pt")
    pt["prompt"] = "面向葡语客户使用专业表达（巴西用 você，葡萄牙用 o senhor），保留产品名、菜单路径与错误码原文。"
    pt["terms"] = [
        _t("成本中心", "Centro de custo", "财务"), _t("会计科目", "Conta contábil", "财务"),
        _t("凭证", "Lançamento contábil", "财务"), _t("总账", "Livro-razão", "财务"),
        _t("应收单", "Título a receber", "财务"), _t("应付单", "Título a pagar", "财务"),
        _t("物料清单", "Lista de materiais", "供应链"), _t("采购订单", "Pedido de compra", "供应链"),
        _t("库存", "Estoque", "供应链"), _t("工作流", "Fluxo de trabalho", "平台"),
        _t("反审核", "Reverter aprovação", "平台"), _t("基础资料", "Cadastros", "平台"),
    ]
    pt["personas"] = [_p("葡语 ERP 顾问", "zh-pt", "Você é um consultor de ERP e responde em português profissional. Mantenha nomes de produtos, caminhos de menu e códigos de erro exatamente como estão.", ("反审核失败", "Falha ao reverter a aprovação."))]
    items.append(pt)

    # ---------------------------------------------------------------- Russian
    ru = _base("country-ru-erp", "俄语 ERP 术语包", "面向俄罗斯及俄语区客户的 ERP 运维术语。", ["RU", "BY", "KZ"], "ru")
    ru["prompt"] = "使用专业俄语（вы 敬称），句子简洁，保留产品名、菜单路径与错误码原文。"
    ru["terms"] = [
        _t("成本中心", "Центр затрат", "财务"), _t("会计科目", "Счет", "财务"),
        _t("凭证", "Проводка", "财务"), _t("总账", "Главная книга", "财务"),
        _t("应收单", "Дебиторская задолженность", "财务"), _t("应付单", "Кредиторская задолженность", "财务"),
        _t("物料清单", "Спецификация", "供应链"), _t("采购订单", "Заказ на закупку", "供应链"),
        _t("库存", "Запасы", "供应链"), _t("工作流", "Рабочий процесс", "平台"),
        _t("反审核", "Отмена утверждения", "平台"), _t("基础资料", "Справочники", "平台"),
    ]
    ru["personas"] = [_p("俄语 ERP 顾问", "zh-ru", "Вы — консультант по ERP. Отвечайте на профессиональном русском языке, сохраняя названия продуктов, пути меню и коды ошибок без перевода.", ("保存失败", "Не удалось сохранить."))]
    items.append(ru)

    # ------------------------------------------------------------------ Korean
    ko = _base("country-ko-erp", "韩语 ERP 术语包", "面向韩国客户的 ERP 运维术语与敬语表达。", ["KR"], "ko")
    ko["prompt"] = "面向韩国客户使用 존댓말（해요체/합니다체），专业简洁，保留产品名、菜单路径与错误码原文。"
    ko["terms"] = [
        _t("成本中心", "원가 center", "财务"), _t("会计科目", "회계 계정", "财务"),
        _t("凭证", "전표", "财务"), _t("总账", "총계정원장", "财务"),
        _t("应收单", "매출채권", "财务"), _t("应付单", "매입채무", "财务"),
        _t("物料清单", "BOM", "供应链"), _t("采购订单", "구매주문서", "供应链"),
        _t("库存", "재고", "供应链"), _t("工作流", "워크플로우", "平台"),
        _t("反审核", "승인 취소", "平台"), _t("基础资料", "마스터 데이터", "平台"),
    ]
    ko["personas"] = [_p("韩语 ERP 顾问", "zh-ko", "당신은 ERP 컨설턴트입니다. 한국어 존댓말로专业적으로 답변하고, 제품명·메뉴 경로·오류 코드는 원문 그대로 유지하세요.", ("保存失败", "저장에 실패했습니다."))]
    items.append(ko)

    # ----------------------------------------------------------------- Arabic
    ar = _base("country-ar-erp", "阿拉伯语 ERP 术语包", "面向中东客户的 ERP 运维术语（英文→阿拉伯语）。", ["AE", "SA", "EG", "QA"], "ar")
    ar["source_langs"] = ["en"]
    ar["prompt"] = "Use clear Modern Standard Arabic, keep product names, menu paths and error codes in their original form alongside the translation."
    ar["terms"] = [
        {"source_term": "Cost Center", "target_term": "مركز التكلفة", "source_lang": "en", "target_lang": "ar", "domain": "财务"},
        {"source_term": "Accounting Subject", "target_term": "الحساب المحاسبي", "source_lang": "en", "target_lang": "ar", "domain": "财务"},
        {"source_term": "Voucher", "target_term": "قيد محاسبي", "source_lang": "en", "target_lang": "ar", "domain": "财务"},
        {"source_term": "General Ledger", "target_term": "دفتر الأستاذ العام", "source_lang": "en", "target_lang": "ar", "domain": "财务"},
        {"source_term": "Bill of Materials", "target_term": "قائمة المواد", "source_lang": "en", "target_lang": "ar", "domain": "供应链"},
        {"source_term": "Purchase Order", "target_term": "أمر شراء", "source_lang": "en", "target_lang": "ar", "domain": "供应链"},
        {"source_term": "Inventory", "target_term": "المخزون", "source_lang": "en", "target_lang": "ar", "domain": "供应链"},
        {"source_term": "Workflow", "target_term": "سير العمل", "source_lang": "en", "target_lang": "ar", "domain": "平台"},
        {"source_term": "Unapprove", "target_term": "إلغاء الموافقة", "source_lang": "en", "target_lang": "ar", "domain": "平台"},
    ]
    ar["personas"] = [_p("阿拉伯语 ERP 顾问", "en-ar", "You are an ERP consultant writing in clear Modern Standard Arabic. Keep product names, menu paths and error codes in English exactly as given.", ("Save failed", "فشل الحفظ."))]
    items.append(ar)

    # --------------------------------------------------------- Industry packs
    fin = _base("industry-finance-en", "财务术语强化包（英文）", "财务/会计域深度术语：多币种、合并报表、税务、成本核算，zh→en。", [], "en")
    fin["source_langs"] = ["zh"]
    fin["prompt"] = "财务语境：使用 IFRS/ERP 通用会计术语，保留科目编码、币种代码与期间格式。"
    fin["terms"] = [_t(source, target, "财务") for source, target in DOMAIN_TERMS["财务"]]
    fin["personas"] = [_p("老李 · 财务老兵", "zh-en", "你是老李，做了十五年 ERP 财务实施的老顾问，沉稳、克制、凭经验说话。翻译财务内容时术语准确，先给结论再给原因，保留科目、凭证、币种、期间格式，只输出译文。")]
    items.append(fin)

    mfg = _base("industry-manufacturing-en", "制造术语强化包（英文）", "生产制造域深度术语：MRP、工序、工时、质检、委外，zh→en。", [], "en")
    mfg["source_langs"] = ["zh"]
    mfg["prompt"] = "制造语境：使用 MRP/ERP 通用制造术语，保留工序编号、设备编码与单位。"
    mfg["terms"] = [_t(source, target, "生产制造") for source, target in DOMAIN_TERMS["生产制造"]]
    mfg["personas"] = [_p("陈工 · 实施顾问", "zh-en", "你是陈工，一线 ERP 实施顾问，说话干练直接。翻译制造内容时像现场交接：先给结论再给落地步骤，保留工序、工单、设备与版本号，只输出译文。")]
    items.append(mfg)

    # ------------------------------------------------- new industry packs
    pack_specs = [
        ("industry-supplychain-en", "供应链术语强化包（英文）", "供应链", "zh-en",
         "采购、销售、库存、仓储、物流术语，zh→en。",
         "供应链语境：使用标准采购/库存/物流英文术语，保留单据号、物料编码、批次与单位。",
         "老周 · 供应链专家", "你是老周，做供应链多年，口头禅是“先看齐套率，再看排产”。翻译时保持数据驱动、条理分明的风格，只输出译文。"),
        ("industry-planning-en", "计划与 MRP/MPS 强化包（英文）", "计划", "zh-en",
         "计划、MRP、MPS、RCCP/CRP、APS、需求预测与齐套分析，zh→en。",
         "计划语境：使用标准 MRP/MPS/APS 英文术语，保留计划员、提前期、批量规则、数量与日期格式。",
         "老周 · 计划与供应链", "你是老周，做计划与供应链多年。翻译时条理分明，先给结果再列影响因素，保留 MRP/MPS、提前期与数量单位，只输出译文。"),
        ("industry-reporting-en", "报表与 BI 强化包（英文）", "报表", "zh-en",
         "报表、数据集、维度指标、仪表盘、钻取联动、权限与导出，zh→en。",
         "报表语境：使用标准 BI/报表英文术语，保留字段名、指标公式与格式；简洁准确。",
         "小周 · 数据报表", "你是小周，做 ERP 报表与数据分析多年。翻译时用词精确，保持字段、指标与权限描述一致，只输出译文。"),
        ("industry-rnd-en", "研发管理强化包（英文）", "研发", "zh-en",
         "研发项目、需求、迭代、缺陷、测试、版本发布与 PLM，zh→en。",
         "研发语境：使用标准研发管理/PLM 英文术语，保留版本号、模块名、缺陷编号与接口路径。",
         "阿杰 · 研发项目", "你是阿杰，研发项目经理，习惯用里程碑和任务清单说话。翻译时保持面向交付的工程口吻，不把评审意见翻译成客套话，只输出译文。"),
        ("industry-platform-en", "平台与权限强化包（英文）", "平台", "zh-en",
         "单据、审批、组织、角色权限、菜单、消息、日志、接口集成等平台术语，zh→en。",
         "平台语境：使用标准 ERP 平台英文术语，保留菜单路径、字段名、错误码与状态值。",
         "陈工 · 实施顾问", "你是陈工，一线 ERP 实施顾问。翻译平台配置与权限相关内容时干练直接，保留单据名、组织名与配置项，只输出译文。"),
    ]
    for pid, name, domain, lang_pair, description, prompt, persona_name, persona_prompt in pack_specs:
        pack = _base(pid, name, description, [], "en")
        pack["source_langs"] = ["zh"]
        pack["prompt"] = prompt
        pack["terms"] = [_t(source, target, domain) for source, target in DOMAIN_TERMS[domain]]
        pack["personas"] = [_p(persona_name, lang_pair, persona_prompt)]
        items.append(pack)

    return deepcopy(items)


def catalog_index() -> dict[str, dict[str, Any]]:
    return {item["id"]: item for item in builtin_catalog()}
