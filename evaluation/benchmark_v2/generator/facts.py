"""benchmark_v2 事实源：项目、企业、证书、合同、人员、财务等结构化事实，
以及由事实确定性推导的需求条目与预期状态（金标）。渲染器与金标共用本文件
的 snippet 函数，保证证据文本一致。"""
from __future__ import annotations

BASE_DATE = "2026-08-28"          # 投标截止/基准日（证书有效期判定）
BASE_YEAR = 2026


# ---------------------------------------------------------------------------
# 证据文本片段（渲染与金标共用）
# ---------------------------------------------------------------------------

def snip_cert(holder: str, c: dict) -> str:
    return (
        f"持证单位为{holder}，所持{c['name']}证书编号为{c['no']}，"
        f"由{c['issuer']}颁发，覆盖范围为{c['scope']}，有效期至{c['valid_until']}。"
    )


def snip_contract(holder: str, c: dict) -> str:
    return (
        f"{holder}与{c['counterparty']}签订{c['name']}，合同金额为{c['amount']}万元，"
        f"签订日期为{c['signed']}，合同范围为{c['scope']}。"
    )


def snip_acceptance(c: dict) -> str:
    return (
        f"{c['name']}已于{c['acceptance_date']}通过{c['counterparty']}组织的验收，"
        f"验收结论为合格，验收报告编号为{c['acceptance_no']}。"
    )


def snip_person(p: dict) -> str:
    return (
        f"{p['role']}由{p['name']}担任，其持有{p['cert_name']}证书，"
        f"证书编号为{p['cert_no']}，由{p['issuer']}颁发，有效期至{p['valid_until']}。"
    )


def snip_finance(company: str, f: dict) -> str:
    return (
        f"经审计，{company}{f['year']}年度营业收入为{f['revenue']}万元，"
        f"净利润为{f['profit']}万元，资产负债率为{f['ratio']}%，审计机构为{f['firm']}。"
    )


def snip_license(company: str, lic: dict) -> str:
    return (
        f"营业执照载明：{company}统一社会信用代码为{lic['code']}，"
        f"法定代表人为{lic['legal_rep']}，注册资本为{lic['capital']}万元，"
        f"成立日期为{lic['founded']}，经营范围包含{lic['scope']}。"
    )


def snip_patent(company: str, p: dict) -> str:
    return (
        f"公司持有发明专利《{p['name']}》，专利号为{p['no']}，"
        f"授权公告日为{p['date']}，权利人为{company}。"
    )


# ---------------------------------------------------------------------------
# 项目配置
# ---------------------------------------------------------------------------

def _cert(cid, name, no, issuer, scope, valid_until, valid_from="2023-01-01"):
    return dict(id=cid, name=name, no=no, issuer=issuer, scope=scope,
                valid_from=valid_from, valid_until=valid_until)


def _contract(cid, name, counterparty, amount, signed, scope,
              acceptance_date=None, acceptance_no=None):
    return dict(id=cid, name=name, counterparty=counterparty, amount=amount,
                signed=signed, scope=scope,
                acceptance_date=acceptance_date, acceptance_no=acceptance_no)


def _person(pid, name, role, cert_name, cert_no, issuer, valid_until):
    return dict(id=pid, name=name, role=role, cert_name=cert_name,
                cert_no=cert_no, issuer=issuer, valid_until=valid_until)


def _patent(pid, name, no, date):
    return dict(id=pid, name=name, no=no, date=date)


def _param(pid, name, value, clause, meets):
    return dict(id=pid, name=name, value=value, clause=clause, meets=meets)


PROJECTS: list[dict] = [
    {
        "id": "p001",
        "name": "云州市政务云平台运维服务采购项目",
        "short": "政务云运维服务",
        "buyer": "云州市大数据管理局",
        "agency": "云州市政府采购中心",
        "budget_wan": 6800,
        "field": "信息化系统集成与运维服务",
        "tender_pages": 92,
        "scanned_doc": None,
        "company": "星澜智算科技有限公司",
        "neighbor": "星澜智算服务有限公司",
        "license": dict(code="91330106MA28XK4P2Q", legal_rep="周明远",
                        capital=8000, founded="2014-03-18",
                        scope="信息系统集成、云平台运维、软件开发与技术服务"),
        "certs": [
            _cert("iso9001", "质量管理体系认证", "ZJ-2023-QMS-1188", "方圆标志认证集团有限公司",
                  "信息系统集成与运维服务", "2027-05-20"),
            _cert("iso14001", "环境管理体系认证", "ZJ-2023-EMS-0771", "方圆标志认证集团有限公司",
                  "同质量管理体系覆盖范围", "2027-05-20"),
            _cert("iso27001", "信息安全管理体系认证", "ZJ-2024-ISMS-0419", "中国网络安全审查技术与认证中心",
                  "信息系统运维与数据处理服务", "2027-11-08"),
            _cert("hitech", "高新技术企业认定", "GR202331002145", "浙江省高新技术企业认定管理工作领导小组办公室",
                  "高新技术企业（软件与信息技术服务）", "2026-12-31"),
            _cert("sysint", "信息系统集成三级资质", "JX-2022-3307", "中国电子信息行业联合会",
                  "信息系统集成三级", "2026-03-15"),   # 已过期 -> expired 金标
            _cert("cmmii", "CMMI3级认证", "CMMI-2023-6641", "ISACA授权评估机构",
                  "软件研发能力成熟度三级", "2028-01-30"),
            _cert("iso45001", "职业健康安全管理体系认证", "ZJ-2022-OHS-3017", "方圆标志认证集团有限公司",
                  "信息系统集成与运维服务", "2025-08-19"),   # 已过期
            _cert("safetystd", "安全生产标准化三级证书", "AQBZH-2022-0918", "浙江省应急管理厅",
                  "安全生产标准化三级", "2025-11-02"),   # 已过期
        ],
        "contracts": [
            _contract("c1", "云州市不动产登记系统运维服务合同", "云州市自然资源和规划局", 3200,
                      "2025-02-14", "不动产登记系统年度运维与升级",
                      "2026-02-20", "YS-2026-0117"),
            _contract("c2", "省交通厅路网监测平台集成合同", "浙江省交通运输厅", 4600,
                      "2024-06-11", "路网监测平台集成与数据治理",
                      "2025-08-19", "YS-2025-0830"),
            _contract("c3", "云州市医疗健康数据平台建设合同", "云州市卫生健康委员会", 1800,
                      "2021-04-08", "医疗健康数据平台一期建设",
                      "2022-03-25", "YS-2022-0456"),   # 近三年窗口外 -> partial
        ],
        "personnel": [
            _person("pm1", "李峻峰", "项目经理", "PMP项目管理专业人士资格", "PMP-3398120",
                    "美国项目管理协会", "2027-09-30"),
            _person("pm2", "王雪晴", "技术负责人", "高级工程师职称证书", "GJZ-2021-55231",
                    "浙江省人力资源和社会保障厅", "2026-01-15"),  # 聘任佐证过期 -> expired
            _person("safety", "赵天宇", "安全工程师", "注册信息安全专业人员证书", "CISP-7741209",
                    "中国信息安全测评中心", "2027-04-12"),
            _person("pm3", "陈嘉树", "项目经理", "PMP项目管理专业人士资格", "PMP-2210563",
                    "美国项目管理协会", "2025-12-31"),   # 已过期 -> expired
        ],
        "patents": [
            _patent("pat1", "一种多云资源统一调度方法", "ZL2021 1 1044822.6", "2023-05-16"),
            _patent("pat2", "面向政务系统的细粒度权限控制方法", "ZL2022 1 0963310.4", "2024-01-09"),
            _patent("pat3", "一种日志异常检测与告警方法", "ZL2023 1 0877451.8", "2025-03-27"),
        ],
        "finance": [
            dict(year=2025, revenue=28600, profit=2410, ratio=42,
                 firm="天健会计师事务所（特殊普通合伙）"),
            dict(year=2024, revenue=25400, profit=1980, ratio=45,
                 firm="天健会计师事务所（特殊普通合伙）"),
        ],
        "params": [
            _param("par1", "系统可用性", "99.95%", "不低于99.95%", True),
            _param("par2", "并发会话处理能力", "单节点支持8000并发会话", "单节点并发会话不低于5000", True),
            _param("par3", "数据备份恢复时间", "恢复时间不超过30分钟", "恢复时间不超过60分钟", True),
            _param("par4", "日志留存周期", "留存180天", "留存不少于365天", False),
            _param("par5", "图形报表生成响应", "标准报表生成响应时间为3秒以内", "响应时间不超过5秒", True),
            _param("par6", "国产操作系统适配", "已通过国产操作系统兼容性认证", "须通过国产操作系统兼容性认证", True),
        ],
        "bank": dict(bank="招商银行云州分行", amount=15000, until="2027-02-28"),
        "quality_years": 3,
        "team": dict(count=46, senior=9, exp_years=8),
        "cities": ["杭州", "宁波", "温州", "嘉兴"],
        "response_hours": 2,
        "recover_hours": 6,
        "insurance": dict(no="BD-2026-3301-8842", amount=5000),
    },
    {
        "id": "p002",
        "name": "临江市轨道交通2号线站房机电安装工程",
        "short": "轨道交通机电安装",
        "buyer": "临江市轨道交通建设有限公司",
        "agency": "临江市公共资源交易中心",
        "budget_wan": 21500,
        "field": "建筑机电安装与智能化工程",
        "tender_pages": 128,
        "scanned_doc": "personnel",
        "company": "恒岳建设工程有限公司",
        "neighbor": "恒岳建设集团有限公司",
        "license": dict(code="91330205MA27QK8D3R", legal_rep="孙建国",
                        capital=12000, founded="2016-07-25",
                        scope="建筑机电安装工程、智能化工程施工、电力设施安装"),
        "certs": [
            _cert("iso9001", "质量管理体系认证", "HZW-2023-QMS-2266", "华信技术检验有限公司",
                  "建筑机电安装工程", "2027-08-14"),
            _cert("iso14001", "环境管理体系认证", "HZW-2023-EMS-0912", "华信技术检验有限公司",
                  "建筑机电安装工程", "2025-11-30"),   # 已过期
            _cert("safetyprod", "安全生产许可证", "（赣）JZ安许证字〔2023〕第004512号", "江西省住房和城乡建设厅",
                  "建筑施工安全生产", "2026-08-08"),   # 基准日前临近过期(过期) -> expired
            _cert("elecgrade", "建筑机电安装工程专业承包一级", "D13520233088", "江西省住房和城乡建设厅",
                  "建筑机电安装工程专业承包一级", "2028-06-30"),
            _cert("hitech", "高新技术企业认定", "GR202336001187", "江西省高新技术企业认定管理工作领导小组办公室",
                  "高新技术企业（智能建筑）", "2026-12-31"),
            _cert("ipc", "信息系统集成三级资质", "JX-2021-5510", "中国电子信息行业联合会",
                  "信息系统集成三级", "2024-12-31"),   # 已过期
        ],
        "contracts": [
            _contract("c1", "临江市图书馆新馆机电安装合同", "临江市文化广电旅游局", 9800,
                      "2024-11-05", "图书馆新馆暖通空调与电气安装",
                      "2025-12-18", "YS-2025-1204"),
            _contract("c2", "临江市体育中心场馆机电改造合同", "临江市体育局", 6400,
                      "2023-08-22", "体育中心场馆机电系统改造", None, None),  # 无验收 -> partial
            _contract("c3", "开发区标准厂房消防工程合同", "临江新区管委会建设局", 2100,
                      "2025-05-30", "标准厂房消防水电安装",
                      "2026-03-11", "YS-2026-0308"),
        ],
        "personnel": [
            _person("pm1", "刘海峰", "项目经理", "一级注册建造师（机电工程）", "赣13620232024118",
                    "江西省住房和城乡建设厅", "2027-06-30"),
            _person("pm2", "郑雅婷", "技术负责人", "高级工程师职称证书", "GJZ-2020-77452",
                    "江西省人力资源和社会保障厅", "2025-09-19"),  # 已过期
            _person("chief", "周维安", "总工程师", "注册公用设备工程师证书", "CS-GD-2019-1108",
                    "住房和城乡建设部", "2028-03-22"),
            _person("pm3", "吴俊杰", "项目经理", "一级注册建造师（机电工程）", "赣13620192015773",
                    "江西省住房和城乡建设厅", "2026-02-28"),  # 已过期
        ],
        "patents": [
            _patent("pat1", "一种站房机电管线综合排布方法", "ZL2022 1 0552190.3", "2024-04-23"),
            _patent("pat2", "基于BIM的机电安装碰撞检测方法", "ZL2023 1 0918845.1", "2025-01-14"),
        ],
        "finance": [
            dict(year=2025, revenue=41200, profit=3350, ratio=51,
                 firm="大华会计师事务所（特殊普通合伙）"),
            dict(year=2024, revenue=37800, profit=2904, ratio=54,
                 firm="大华会计师事务所（特殊普通合伙）"),
        ],
        "params": [
            _param("par1", "暖通系统温控精度", "温度控制偏差不超过±0.5℃", "温控偏差不超过±1℃", True),
            _param("par2", "消防泵组启动时间", "启动时间不超过10秒", "启动时间不超过5秒", False),
            _param("par3", "配电系统谐波治理", "总谐波畸变率低于3%", "总谐波畸变率不高于5%", True),
            _param("par4", "电梯运行平稳性", "运行加速度不超过0.8m/s²", "加速度不超过1.0m/s²", True),
            _param("par5", "综合布线衰减指标", "衰减值不大于18dB", "衰减不得大于25dB", True),
            _param("par6", "节能率", "综合节能率达到22%", "节能率不低于25%", False),
        ],
        "bank": dict(bank="工商银行临江分行", amount=20000, until="2026-01-31"),  # 已过期
        "quality_years": 2,
        "team": dict(count=68, senior=12, exp_years=10),
        "cities": ["南昌", "九江", "赣州", "宜春", "上饶"],
        "response_hours": 4,
        "recover_hours": 12,
        "insurance": dict(no="GC-2026-4417-2208", amount=8000),
    },
    {
        "id": "p003",
        "name": "华兴银行数据中心灾备系统建设项目",
        "short": "银行灾备系统建设",
        "buyer": "华兴银行股份有限公司",
        "agency": "华兴银行集中采购中心",
        "budget_wan": 12400,
        "field": "数据中心与灾备系统建设",
        "tender_pages": 108,
        "scanned_doc": "personnel",
        "company": "启明信息技术股份有限公司",
        "neighbor": "启明信息技术服务有限公司",
        "license": dict(code="91440300MA5F8TR9L6", legal_rep="高子昂",
                        capital=3000, founded="2021-09-06",
                        scope="计算机系统集成、数据中心工程、信息安全服务"),
        "certs": [
            _cert("iso9001", "质量管理体系认证", "QM-2024-3390", "中质协质量保证中心",
                  "计算机系统集成与灾备系统建设", "2027-07-19"),
            _cert("iso20000", "信息技术服务管理体系认证", "IT-2024-2055", "中质协质量保证中心",
                  "信息技术服务管理", "2027-07-19"),
            _cert("security3", "信息系统安全等保三级测评机构认定", "DBS-2022-0813", "公安部信息安全等级保护评估中心",
                  "网络安全等级保护测评", "2025-06-30"),   # 已过期
            _cert("hitech", "高新技术企业认定", "GR202544002731", "广东省高新技术企业认定管理工作领导小组办公室",
                  "高新技术企业（信息安全）", "2028-12-31"),
            _cert("sysint", "信息系统集成二级资质", "JX-2020-1193", "中国电子信息行业联合会",
                  "信息系统集成二级", "2023-12-31"),   # 已过期
            _cert("financeit", "金融信息系统集成资质", "JR-2023-0776", "中国银行业协会信息科技专委会",
                  "银行核心系统集成", "2027-10-11"),
            _cert("iso14001", "环境管理体系认证", "QM-2022-EM-5541", "中质协质量保证中心",
                  "计算机系统集成与灾备系统建设", "2025-12-31"),   # 已过期
        ],
        "contracts": [
            _contract("c1", "华南农商银行灾备中心建设合同", "华南农村商业银行", 7300,
                      "2024-03-19", "同城双活灾备中心建设",
                      "2025-05-26", "YS-2025-0519"),
            _contract("c2", "粤港澳大湾区政务云容灾平台合同", "广东省政务服务数据管理局", 3800,
                      "2022-09-13", "政务云容灾备份平台建设",
                      "2023-11-30", "YS-2023-1129"),   # 窗口外 -> partial
            _contract("c3", "地方城商行核心系统灾备改造合同", "临江城市商业银行", 2600,
                      "2025-08-04", "核心系统灾备改造", None, None),  # 无验收 -> partial
        ],
        "personnel": [
            _person("pm1", "徐若澜", "项目经理", "PMP项目管理专业人士资格", "PMP-4412908",
                    "美国项目管理协会", "2028-02-29"),
            _person("pm2", "唐亦辰", "技术负责人", "高级信息系统项目管理师证书", "GRXT-2021-66314",
                    "工业和信息化部教育与考试中心", "2026-05-31"),  # 已过期
            _person("seclead", "沈知遥", "安全负责人", "注册信息安全专业人员证书", "CISP-8853102",
                    "中国信息安全测评中心", "2027-12-16"),
            _person("pm3", "陆景行", "项目经理", "PMP项目管理专业人士资格", "PMP-3056719",
                    "美国项目管理协会", "2025-10-31"),  # 已过期
        ],
        "patents": [
            _patent("pat1", "一种跨机房数据同步一致性校验方法", "ZL2022 1 1176632.9", "2024-06-05"),
            _patent("pat2", "面向灾备切换的流量调度方法", "ZL2023 1 0633908.2", "2025-02-18"),
            _patent("pat3", "一种备份数据恢复完整性验证方法", "ZL2024 1 0145527.5", "2025-11-21"),
        ],
        "finance": [
            dict(year=2025, revenue=19800, profit=1520, ratio=38,
                 firm="德勤华永会计师事务所（特殊普通合伙）"),
            dict(year=2024, revenue=17350, profit=1260, ratio=41,
                 firm="德勤华永会计师事务所（特殊普通合伙）"),
        ],
        "params": [
            _param("par1", "双活同步时延", "同城双机房数据同步时延不超过5ms", "同步时延不大于10ms", True),
            _param("par2", "灾备切换时间", "自动切换时间不超过60秒", "切换时间不超过120秒", True),
            _param("par3", "数据恢复点目标", "RPO为零数据丢失", "RPO不大于5分钟", True),
            _param("par4", "备份保留周期", "仅保留最近30天备份", "备份保留不少于180天", False),
            _param("par5", "国产数据库适配", "已完成主流国产数据库适配认证", "须完成国产数据库适配认证", True),
            _param("par6", "加密传输", "采用国密SM4算法加密传输", "须支持国密算法加密传输", True),
        ],
        "bank": dict(bank="建设银行深圳分行", amount=9000, until="2027-04-30"),
        "quality_years": 1,
        "team": dict(count=38, senior=7, exp_years=7),
        "cities": ["深圳", "广州", "佛山"],
        "response_hours": 2,
        "recover_hours": 4,
        "insurance": dict(no="ZR-2026-7710-6634", amount=6000),
    },
]

# 文档键与材料类型
DOC_TYPES = {
    "license": "business_license",
    "certs": "qualification_certificate",
    "contracts": "project_experience",
    "personnel": "personnel_certificate",
    "finance": "financial_document",
    "credit": "credit_record",
    "ip": "technical_document",
    "tech": "technical_document",
    "bank": "financial_document",
    "neighbor": "qualification_certificate",
}

DOC_TITLES = {
    "license": "营业执照及公司概况汇编",
    "certs": "资质与体系认证证书汇编",
    "contracts": "业绩合同与验收报告汇编",
    "personnel": "人员资格证书汇编",
    "finance": "财务审计报告汇编",
    "credit": "信用、纳税与社保记录汇编",
    "ip": "知识产权证书汇编",
    "tech": "技术响应与服务能力汇编",
    "bank": "银行资信证明汇编",
    "neighbor": "关联企业资质材料（近名比对件）",
}

# 各材料文档目标页数（汇编式文档）
DOC_PAGES = {
    "license": 8, "certs": 18, "contracts": 16, "personnel": 12,
    "finance": 10, "credit": 8, "ip": 8, "tech": 12, "bank": 6, "neighbor": 8,
}


def expired(valid_until: str) -> bool:
    return valid_until < BASE_DATE


# ---------------------------------------------------------------------------
# 需求条目构建：由事实确定性推导
# ---------------------------------------------------------------------------

def _ev(doc: str, anchor: str, text: str) -> dict:
    return {"document_key": doc, "anchor": anchor, "text": text}


def build_requirements(proj: dict) -> list[dict]:
    company = proj["company"]
    neighbor = proj["neighbor"]
    lic = proj["license"]
    reqs: list[dict] = []

    def add(category, mandatory, clause, status, evidence=()):
        reqs.append(dict(category=category, mandatory=mandatory,
                         clause=clause, expected_status=status,
                         evidence=list(evidence)))

    certs = {c["id"]: c for c in proj["certs"]}
    contracts = {c["id"]: c for c in proj["contracts"]}
    persons = {p["id"]: p for p in proj["personnel"]}
    big = max(proj["contracts"], key=lambda c: c["amount"])
    small = min(proj["contracts"], key=lambda c: c["amount"])

    # ---- 资格类 ----
    add("qualification", True,
        f"投标人营业执照经营范围应包含{proj['short']}所涉业务，企业须依法登记并持续经营。",
        "matched", [_ev("license", "license:main", snip_license(company, lic))])
    founded_year = BASE_YEAR - int(lic["founded"][:4])
    add("qualification", True,
        "投标人成立时间不得少于10年，须提供营业执照或登记文件予以证明。",
        "matched" if founded_year >= 10 else "mismatch",
        [_ev("license", "license:main", snip_license(company, lic))])
    capital_thr = int(lic["capital"] * 0.7)
    add("qualification", True,
        f"投标人注册资本不低于{capital_thr}万元。",
        "matched", [_ev("license", "license:main", snip_license(company, lic))])
    for c in proj["certs"]:
        cert_ref = c["name"] if c["name"].endswith("证书") else f"{c['name']}证书"
        add("qualification", True,
            f"投标人须持有有效的{cert_ref}，且证书在投标截止日仍处于有效期内。",
            "expired" if expired(c["valid_until"]) else "matched",
            [_ev("certs", f"cert:{c['id']}", snip_cert(company, c))])
    # 银行资信
    bk = proj["bank"]
    add("qualification", True,
        "投标人须提供银行资信证明，综合授信额度不低于16000万元且证明在有效期内。",
        "expired" if expired(bk["until"]) else ("matched" if bk["amount"] >= 16000 else "mismatch"),
        [_ev("bank", "bank:main",
             f"{bk['bank']}为{company}出具资信证明，核定综合授信额度为{bk['amount']}万元，有效期至{bk['until']}。")])
    # 信用/纳税/社保/无事故（credit 文档 statements）
    add("qualification", True,
        "投标人在信用中国网站不得有失信被执行人记录，近三年无重大税收违法记录。",
        "matched", [_ev("credit", "credit:record",
             f"经核查，{company}在信用中国网站无失信被执行人记录，近三年无重大税收违法记录。")])
    add("qualification", True,
        "投标人纳税信用等级须为A级，投标截止日前一个年度无欠税记录。",
        "matched", [_ev("credit", "credit:tax",
             f"{company}纳税信用等级为A级，2025年度按时缴纳全部应缴税款，无欠税记录。")])
    add("qualification", True,
        "投标人须为全部在册员工正常缴纳社会保险，近12个月无断缴记录。",
        "matched", [_ev("credit", "credit:social",
             f"社保缴纳证明显示，{company}近12个月为全部在册员工正常缴纳社会保险，无断缴记录。")])
    add("qualification", True,
        "投标人近三年内不得发生重大质量事故与安全生产事故。",
        "matched", [_ev("credit", "credit:noaccident",
             f"公司声明并承诺：近三年内未发生重大质量事故与安全生产事故。")])
    # 财务
    fin = proj["finance"][0]
    add("qualification", True,
        f"投标人2025年度经审计营业收入不低于{int(fin['revenue'] * 0.8)}万元。",
        "matched", [_ev("finance", "finance:2025", snip_finance(company, fin))])
    add("qualification", True,
        f"投标人2025年度经审计营业收入不低于{int(fin['revenue'] * 1.6)}万元。",
        "mismatch", [_ev("finance", "finance:2025", snip_finance(company, fin))])
    add("qualification", True,
        "投标人资产负债率不高于70%，以最近一期经审计财务报告为准。",
        "matched", [_ev("finance", "finance:2025", snip_finance(company, fin))])
    # 业绩
    c1, c2, c3 = (contracts.get(k) for k in ("c1", "c2", "c3"))
    add("qualification", True,
        "投标人近三年内须完成不低于2个同类业绩，并提供合同与验收证明。",
        "matched", [_ev("contracts", "contract:c1", snip_contract(company, c1)),
                    _ev("contracts", "contract:c2", snip_contract(company, c2))])
    add("qualification", True,
        f"投标人单个同类业绩合同金额不低于{int(big['amount'] * 0.8)}万元。",
        "matched", [_ev("contracts", f"contract:{big['id']}", snip_contract(company, big))])
    add("qualification", True,
        f"投标人单个同类业绩合同金额不低于{int(big['amount'] * 1.5)}万元。",
        "mismatch", [_ev("contracts", f"contract:{big['id']}", snip_contract(company, big))])
    # 联合证据：合同+验收（c1 有验收）
    add("qualification", True,
        "投标人须提供至少1个已竣工验收的同类业绩，须同时提供合同关键页与验收报告。",
        "matched", [_ev("contracts", "contract:c1", snip_contract(company, c1)),
                    _ev("contracts", "accept:c1", snip_acceptance(c1))])
    # 无验收业绩 -> partial（找无验收的合同，fallback c3）
    noacc = next((c for c in proj["contracts"] if not c["acceptance_date"]), c3)
    add("qualification", True,
        "投标人须提供已验收的同类业绩合同及对应验收报告，合同与验收文件须相互对应。",
        "partial" if not noacc["acceptance_date"] else "matched",
        [_ev("contracts", f"contract:{noacc['id']}", snip_contract(company, noacc))]
        + ([_ev("contracts", f"accept:{noacc['id']}", snip_acceptance(noacc))]
           if noacc["acceptance_date"] else []))
    # 窗口外业绩 -> partial（金额达标但日期在窗口外）
    old = min(proj["contracts"], key=lambda c: c["signed"])
    add("qualification", True,
        f"投标人近三年内签订的单项合同金额须不低于{int(old['amount'] * 0.85)}万元。",
        "partial", [_ev("contracts", f"contract:{old['id']}", snip_contract(company, old))])
    # 人员证书
    for p in proj["personnel"]:
        add("qualification", True,
            f"{p['role']}须持有有效的{p['cert_name']}，证书在投标截止日仍处于有效期内。",
            "expired" if expired(p["valid_until"]) else "matched",
            [_ev("personnel", f"person:{p['id']}", snip_person(p))])
    # 知识产权数量
    add("qualification", True,
        "投标人须持有不少于2项与本项目相关的发明专利且权利人为投标人本身。",
        "matched", [_ev("ip", f"patent:{p['id']}", snip_patent(company, p))
                    for p in proj["patents"][:2]])
    add("qualification", True,
        "投标人须持有不少于4项与本项目相关的发明专利且权利人为投标人本身。",
        "partial", [_ev("ip", f"patent:{p['id']}", snip_patent(company, p))
                    for p in proj["patents"]])
    # 驻场承诺（personnel 文档 statement）
    pm1 = persons["pm1"]
    add("qualification", True,
        f"项目经理{pm1['name']}须承诺全程驻场，项目实施期间不得无故离开项目现场。",
        "matched", [_ev("personnel", "person:pm1_duty",
             f"项目经理{pm1['name']}承诺：本项目实施期间本人全程驻场，未经采购人书面同意不离开项目现场。")])
    # 近名错误实体 -> mismatch
    nb_cert = {"name": "广播电视节目制作经营许可证", "no": "（京）字第08417号",
               "issuer": "国家广播电视总局", "scope": "广播电视节目制作经营",
               "valid_until": "2028-12-31"}
    add("qualification", True,
        "投标人须持有有效的广播电视节目制作经营许可证。",
        "mismatch", [_ev("neighbor", "neighbor:cert", snip_cert(neighbor, nb_cert))])
    # 缺失类（材料中无任何对应证据）
    add("qualification", True,
        "投标人须持有特种设备安装改造维修许可证并在有效期内。",
        "missing")
    add("qualification", True,
        "项目团队须配备持注册安全工程师证书的人员不少于2名。",
        "missing")
    add("qualification", True,
        "投标人须获得省级以上科学技术奖一项及以上。",
        "missing")
    add("qualification", True,
        "投标人须建有通过CNAS认可的实验室并在认可范围内。",
        "missing")
    add("qualification", True,
        "项目团队须配备持网络规划设计师证书的人员不少于1名。",
        "missing")
    add("qualification", True,
        "投标人须持有有效的ISO37301合规管理体系认证证书。",
        "missing")
    add("qualification", True,
        "项目团队中须包含外籍技术专家且其持有有效工作许可。",
        "missing")
    # 补充不匹配/部分条目：小额合同门槛、净利润门槛、项目经理数量、旧验收窗口
    add("qualification", True,
        f"投标人单个同类业绩合同金额不低于{int(small['amount'] * 2)}万元。",
        "mismatch", [_ev("contracts", f"contract:{small['id']}", snip_contract(company, small))])
    add("qualification", True,
        f"投标人2025年度经审计净利润不低于{int(fin['profit'] * 2)}万元。",
        "mismatch", [_ev("finance", "finance:2025", snip_finance(company, fin))])
    pm_persons = [p for p in proj["personnel"] if p["role"] == "项目经理"][:2]
    valid_pm = sum(1 for p in pm_persons if not expired(p["valid_until"]))
    add("qualification", True,
        "项目经理须不少于2名且所持证书在投标截止日仍处于有效期内。",
        "matched" if valid_pm >= 2 else "partial",
        [_ev("personnel", f"person:{p['id']}", snip_person(p)) for p in pm_persons])
    acc_contracts = [c for c in proj["contracts"] if c["acceptance_date"]]
    if acc_contracts:
        oldacc = min(acc_contracts, key=lambda c: c["acceptance_date"])
        add("qualification", True,
            "投标人已验收业绩须为近三年内验收合格的同类业绩。",
            "matched" if oldacc["acceptance_date"] >= "2023-08-28" else "partial",
            [_ev("contracts", f"contract:{oldacc['id']}", snip_contract(company, oldacc)),
             _ev("contracts", f"accept:{oldacc['id']}", snip_acceptance(oldacc))])

    # ---- 技术类 ----
    for par in proj["params"]:
        add("technical", True,
            f"所投产品{par['name']}指标须满足：{par['clause']}。",
            "matched" if par["meets"] else "mismatch",
            [_ev("tech", f"param:{par['id']}",
                 f"所投产品{par['name']}方面的指标为：{par['value']}。")])
    cities = proj["cities"]
    add("technical", True,
        f"投标人须在不少于{max(2, len(cities) - 1)}个城市设有常驻服务网点。",
        "matched", [_ev("tech", "tech:network",
             f"公司在{'、'.join(cities)}等{len(cities)}个城市设有常驻服务网点，可保障2小时内到达现场。")])
    add("technical", True,
        f"投标人故障应急响应时间须不超过{max(2, proj['response_hours'])}小时并有书面服务承诺。",
        "matched", [_ev("tech", "tech:response",
             f"公司书面承诺：故障应急响应时间不超过{proj['response_hours']}小时，7×24小时值班。")])
    add("technical", True,
        "投标人故障恢复时间须不超过4小时。",
        "matched" if proj["recover_hours"] <= 4 else "mismatch",
        [_ev("tech", "tech:recover",
             f"公司服务承诺：一般故障 4 小时内恢复，重大故障恢复时间不超过{proj['recover_hours']}小时。")])
    tm = proj["team"]
    add("technical", True,
        f"项目团队总人数须不少于{int(tm['count'] * 0.65)}人，成员平均行业经验5年以上。",
        "matched", [_ev("tech", "tech:team",
             f"项目团队共{tm['count']}人，其中高级工程师{tm['senior']}人，成员平均行业经验{tm['exp_years']}年以上，均在本公司参加社保。")])
    add("technical", True,
        f"项目团队高级工程师人数须不少于{tm['senior'] + 3}人。",
        "partial", [_ev("tech", "tech:team",
             f"项目团队共{tm['count']}人，其中高级工程师{tm['senior']}人，成员平均行业经验{tm['exp_years']}年以上，均在本公司参加社保。")])
    add("technical", True,
        "所投平台须支持私有化部署，全部数据存储于采购人自有环境，不得向外部传输。",
        "matched", [_ev("tech", "tech:private",
             "所投平台支持私有化部署，全部数据存储于采购人自有环境，不向任何外部系统传输。")])
    add("technical", True,
        "所投产品须通过原厂授权代理渠道供货，并提供原厂售后服务承诺函。",
        "missing")
    add("technical", True,
        "所投系统须通过信息系统安全等级保护三级测评并取得测评报告。",
        "missing" if "security3" not in certs else
        ("expired" if expired(certs["security3"]["valid_until"]) else "matched"),
        ([_ev("certs", "cert:security3", snip_cert(company, certs["security3"]))]
         if "security3" in certs else []))

    # ---- 商务类 ----
    add("business", True,
        "投标人质量保证期须不少于2年，保修范围覆盖全部交付内容。",
        "matched" if proj["quality_years"] >= 2 else "mismatch",
        [_ev("contracts", "contracts:quality",
             f"合同约定质量保证期为{proj['quality_years']}年，保修范围覆盖全部交付内容。")])
    add("business", True,
        "投标人须接受招标文件规定的付款条件：合同签订后支付30%，验收合格后支付至90%，质保期满后付清余款。",
        "matched", [_ev("tech", "tech:payment",
             "公司接受招标文件规定的付款条件：合同签订后支付30%，验收合格后支付至90%，质保期满后付清余款。")])
    ins = proj["insurance"]
    add("business", True,
        f"投标人须投保相应责任保险，保险金额不低于{int(ins['amount'] * 0.6)}万元且保单在有效期内。",
        "matched", [_ev("credit", "credit:insurance",
             f"公司已投保相应责任保险，保单号为{ins['no']}，保险金额{ins['amount']}万元，保单在有效期内。")])
    add("business", True,
        "投标人承诺本项目不转包、不违法分包；如需分包须事先取得采购人书面同意。",
        "matched", [_ev("contracts", "contracts:subcontract",
             "公司承诺本项目不转包、不违法分包；如确需分包，将事先取得采购人书面同意。")])

    # ---- 评分类 ----
    add("scoring", False,
        "评分因素：投标人近三年同类业绩数量，每增加1个得2分，最高10分。",
        "matched", [_ev("contracts", f"contract:{c['id']}", snip_contract(company, c))
                    for c in proj["contracts"]])
    add("scoring", False,
        "评分因素：投标人持有发明专利数量，与项目相关且未过期的每项得2分，最高6分。",
        "matched", [_ev("ip", f"patent:{p['id']}", snip_patent(company, p))
                    for p in proj["patents"]])
    add("scoring", False,
        "评分因素：项目团队高级工程师人数不少于10人得满分，每少1人扣1分。",
        "partial" if tm["senior"] < 10 else "matched",
        [_ev("tech", "tech:team",
             f"项目团队共{tm['count']}人，其中高级工程师{tm['senior']}人，成员平均行业经验{tm['exp_years']}年以上，均在本公司参加社保。")])
    add("scoring", False,
        "评分因素：投标人财务状况以最近一期审计报告为准，营业收入达标且资产负债率低于50%得满分。",
        "matched" if fin["ratio"] < 50 else "partial",
        [_ev("finance", "finance:2025", snip_finance(company, fin))])
    add("scoring", False,
        "评分因素：投标人持有省级以上科技奖励得3分，无奖励不得分。",
        "missing")
    iso = certs.get("iso9001")
    add("scoring", False,
        "评分因素：投标人持有有效的质量管理体系认证证书得2分。",
        "matched" if iso and not expired(iso["valid_until"]) else "partial",
        [_ev("certs", "cert:iso9001", snip_cert(company, iso))] if iso else [])

    # ---- 提交类（生产管线确定性路由为 pending_review）----
    add("submission", True,
        "投标文件须附投标保证金缴纳凭证或银行保函复印件并加盖投标人公章。",
        "pending_review")
    add("submission", True,
        "法定代表人参与投标的须提供身份证明，授权委托的须提供授权委托书及被授权人身份证复印件。",
        "pending_review")
    add("submission", True,
        "投标文件须按要求逐页加盖投标人公章并由法定代表人或授权代表签字。",
        "pending_review")
    add("submission", True,
        "以联合体形式投标的，须提交联合体共同投标协议并明确牵头单位与分工。",
        "pending_review")

    for i, r in enumerate(reqs, 1):
        r["local_id"] = f"{proj['id']}_r{i:03d}"
    return reqs
