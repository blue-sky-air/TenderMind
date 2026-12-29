"""版式引擎 + 中文样板文本库（benchmark_v2 数据集生成器共用）。"""
from __future__ import annotations

import random
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

W, H = A4
MARGIN = 56
BODY_SIZE = 10.5
BODY_LEADING = 17
TITLE_SIZE = 17
HEADING_SIZE = 13

import os

_HERE = Path(__file__).resolve().parent
_FONT_CANDIDATES = [
    str(_HERE / "fonts" / "wqy-microhei.ttc"),
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    "/tmp/opencode/fonts/wqy-microhei.ttc",
]
if os.environ.get("BENCH_FONT"):
    _FONT_CANDIDATES.insert(0, os.environ["BENCH_FONT"])


def register_fonts() -> tuple[str, str]:
    last_err: Exception | None = None
    for path in _FONT_CANDIDATES:
        if not Path(path).exists():
            continue
        try:
            pdfmetrics.registerFont(TTFont("CJK", path, subfontIndex=0))
            # 微黑仅有常规字重：粗体以同字体文件注册（靠字号区分层级）
            pdfmetrics.registerFont(TTFont("CJK-B", path, subfontIndex=0))
            return "CJK", "CJK-B"
        except Exception as exc:  # noqa: BLE001 - 换下一个候选
            last_err = exc
    raise RuntimeError(
        f"无可用的 glyf 轮廓 CJK 字体（候选已试：{_FONT_CANDIDATES}）：{last_err}"
        "注：Noto CJK 的 TTC 为 CFF 轮廓，reportlab 不支持。"
    )


def _wrap_widths(text: str, font: str, size: float, max_width: float) -> list[str]:
    lines: list[str] = []
    current = ""
    for ch in text:
        trial = current + ch
        if pdfmetrics.stringWidth(trial, font, size) > max_width and current:
            lines.append(current)
            current = ch
        else:
            current = trial
    if current:
        lines.append(current)
    return lines


class CanvasDoc:
    """逐页版式画布：页数按预算精确控制，锚点记录文本所在页。"""

    def __init__(self, path: Path, header: str):
        self.font, self.font_bold = register_fonts()
        self.c = canvas.Canvas(str(path), pagesize=A4)
        self.header = header
        self.page = 1
        self.y = H - 78
        self.anchors: dict[str, int] = {}

    def _footer(self) -> None:
        self.c.setFont(self.font, 8.5)
        self.c.setFillGray(0.35)
        self.c.drawCentredString(W / 2, 36, f"{self.header}  ·  第 {self.page} 页")
        self.c.setFillGray(0)

    def new_page(self) -> None:
        self._footer()
        self.c.showPage()
        self.page += 1
        self.y = H - 78
        self.c.setFont(self.font, 8.5)
        self.c.setFillGray(0.45)
        self.c.drawString(MARGIN, H - 52, self.header)
        self.c.setFillGray(0)

    def start(self) -> None:
        self.c.setFont(self.font, 8.5)
        self.c.setFillGray(0.45)
        self.c.drawString(MARGIN, H - 52, self.header)
        self.c.setFillGray(0)

    def finish(self) -> int:
        self._footer()
        self.c.save()
        return self.page

    def _ensure(self, needed: float) -> None:
        if self.y - needed < 64:
            self.new_page()

    def heading(self, text: str, size: float = HEADING_SIZE, gap: float = 10) -> None:
        self._ensure(size + gap)
        self.c.setFont(self.font_bold, size)
        self.c.drawString(MARGIN, self.y - size, text)
        self.y -= size + gap
        self.c.setFont(self.font, BODY_SIZE)

    def paragraph(
        self,
        text: str,
        *,
        anchor: str | None = None,
        keep_together: bool = False,
        size: float = BODY_SIZE,
        leading: float = BODY_LEADING,
        indent: int = 2,
    ) -> None:
        max_w = W - 2 * MARGIN
        body = ("　" * indent + text) if indent else text
        lines = _wrap_widths(body, self.font, size, max_w)
        need = len(lines) * leading + 6
        if keep_together:
            self._ensure(need)
        if anchor is not None:
            self.anchors[anchor] = self.page
        self.c.setFont(self.font, size)
        for line in lines:
            if self.y - leading < 64:
                self.new_page()
                self.c.setFont(self.font, size)
                if anchor is not None:
                    self.anchors[anchor] = self.page
            self.c.drawString(MARGIN, self.y - leading, line)
            self.y -= leading
        self.y -= 6

    def table(self, rows: list[list[str]], col_widths: list[float] | None = None) -> None:
        if not rows:
            return
        cols = len(rows[0])
        total_w = W - 2 * MARGIN
        widths = col_widths or [total_w / cols] * cols
        self.c.setFont(self.font, 9.5)
        for r, row in enumerate(rows):
            cell_lines = [
                _wrap_widths(str(cell), self.font, 9.5, widths[i] - 10)
                for i, cell in enumerate(row)
            ]
            row_h = max(len(cl) for cl in cell_lines) * 14 + 8
            self._ensure(row_h)
            x = MARGIN
            y_top = self.y
            self.c.setFillGray(0.88 if r == 0 else 1)
            self.c.rect(x, y_top - row_h, sum(widths), row_h, stroke=1, fill=1)
            self.c.setFillGray(0)
            for i, lines in enumerate(cell_lines):
                ty = y_top - 12
                for line in lines:
                    self.c.drawString(x + 5, ty, line)
                    ty -= 14
                x += widths[i]
            self.y = y_top - row_h

# ---------------------------------------------------------------------------
# 样板文本库：按主题的句子模板，槽位由项目事实填充
# ---------------------------------------------------------------------------

def _sent(rng: random.Random, bank: list[str], slots: dict[str, str]) -> str:
    tpl = rng.choice(bank)
    for key, value in slots.items():
        tpl = tpl.replace("{" + key + "}", value)
    return tpl


TENDER_SENTENCES = [
    "本项目采购人{buyer}，采购代理机构负责本次招标活动的组织与实施，投标人应当认真阅读招标文件全部内容。",
    "投标文件应当按照招标文件规定的格式编制，内容完整、签章齐全，字迹清晰可辨，不得涂改。",
    "投标人参加本项目投标前，应自行在中国政府采购网等公开渠道核查自身信用记录。",
    "本项目的评审委员会由采购人代表和评审专家组成，名单在评审开始前依法确定并保密。",
    "投标报价应当包含完成本项目全部工作内容所需的全部费用，采购人不再另行支付任何费用。",
    "投标人不得以任何方式串通投标、围标，不得以向评审人员行贿等不正当手段谋取中标。",
    "招标文件售价为零，本项目不收取标书费，投标人可通过公共资源交易平台免费下载。",
    "投标保证金应当从投标人基本账户转出，以银行保函方式提交的，保函有效期须覆盖投标有效期。",
    "本项目合同履行期限自合同生效之日起计算，具体工作量以采购人确认的任务单为准。",
    "中标人应当在中标通知书发出之日起十日内与采购人签订合同，不得提出额外附加条件。",
    "投标人所报价格明显低于其他投标报价时，评审委员会有权要求其作出书面说明。",
    "本项目设有最高投标限价，超过限价的投标按无效投标处理，限价在本文件前款中载明。",
    "投标人应保证所提交材料的真实性，发现虚假材料的，取消中标资格并记入不良行为记录。",
    "本项目执行政府采购促进中小企业发展政策，符合条件的小微企业可享受相应价格扣除。",
    "合同履行中如需变更采购内容的，应当签订补充协议，变更金额不得超过原合同金额的百分之十。",
    "本项目通过全流程电子化方式评审，投标文件解密时长不足的视为放弃投标。",
    "评审期间投标人不得向评审委员会成员打听评审情况，否则按无效投标处理。",
    "本项目不接受联合体投标（本文件另有载明的除外），投标人应当以独立法人身份参加。",
    "中标人不得将本项目转包给他人，如需分包应当事先取得采购人书面同意并对分包商负责。",
    "投标人报价中应当单独列示增值税税额，含税价与不含税价不一致的，以含税价为准。",
]

CONTRACT_SENTENCES = [
    "本合同所称货物或服务范围以附件清单为准，未经采购人书面确认不得增减或替换。",
    "乙方应当建立项目工作台账，按月向甲方提交工作进展报告并配合阶段性检查验收。",
    "因乙方原因造成工期延误的，每延误一日按合同总价的万分之三向甲方支付违约金。",
    "甲方有权对乙方履行情况进行监督检查，乙方应当予以配合并提供相关记录。",
    "本合同项下全部成果的知识产权归甲方所有，乙方仅享有法律规定的署名权。",
    "乙方应对履行合同过程中知悉的甲方商业秘密承担保密义务，保密期限为合同终止后三年。",
    "合同履行期间遇不可抗力致使合同无法履行的，双方协商处理，互不承担违约责任。",
    "乙方交付成果不符合合同约定的，甲方有权要求限期整改，整改两次仍不合格的有权解除合同。",
    "付款条件以甲方验收合格为前提，未经验收的阶段成果不作为支付依据。",
    "乙方应指定项目负责人，负责人变更须提前五个工作日书面通知甲方并取得同意。",
    "本合同争议解决方式为提交甲方所在地仲裁委员会仲裁，或依法向人民法院提起诉讼。",
    "双方确认合同履行中形成的全部电子文档应当通过甲方指定的系统归档留存。",
]

COMPANY_SENTENCES = [
    "公司自成立以来始终专注于{field}领域，逐步形成了覆盖研发、交付与运维的完整服务体系。",
    "公司现有员工中，技术研发人员占比超过六成，核心团队成员平均拥有八年以上行业经验。",
    "公司建立了完善的质量管理体系，各业务环节均有明确的职责分工与过程控制要求。",
    "近年来公司持续加大研发投入，在{field}方向布局多项核心技术并形成自主知识产权。",
    "公司秉承合规经营的原则，各项资质证书均在有效期内按要求完成年度审核与维护。",
    "公司总部设有统一的综合管理部门，负责财务、人力、行政与法务等职能工作。",
    "公司在三十余个城市设有服务网点，可为客户就近提供现场技术支持与售后服务。",
    "公司高度重视信息安全建设，通过了相关认证并建立了覆盖全部办公场所的网络防护体系。",
    "公司与多家行业伙伴保持长期合作，联合开展产品适配与技术验证工作。",
    "公司经营状况良好，近三年收入保持稳定增长，资产结构健康，偿债能力满足业务发展需要。",
]

CERT_SENTENCES = [
    "本证书由发证机构依据相关国家标准与行业规范，经文件审查与现场审核后颁发。",
    "持证单位应当按照证书规定的范围开展业务，证书有效期内应接受发证机构的监督审核。",
    "证书信息可在发证机构官方网站查询验证，查询时请注意证书编号与持证单位名称的正确填写。",
    "如持证单位名称、地址或法定代表人发生变更，应当及时向发证机构申请变更登记。",
    "本证书不得涂改、转让或出借，遗失证书的持证单位应向发证机构申请补发。",
    "监督审核通常每年进行一次，审核不通过的将暂停或撤销证书并在官网上公告。",
    "证书覆盖范围以证书载明的业务领域为准，超出范围的业绩不得引用本证书。",
]

CONTRACT_DOC_SENTENCES = [
    "本合同为双方经友好协商后签订，合同条款以正文约定为准，附件与正文具有同等法律效力。",
    "合同履行期间，承包方应按进度计划提交阶段成果并接受发包方组织的检查。",
    "工程或服务内容如发生变更，双方应签署书面变更单，口头约定不作为结算依据。",
    "竣工验收合格后，承包方应提交完整的验收资料并配合办理结算手续。",
    "合同价款的支付进度与节点成果完成情况挂钩，预付款比例在专用条款中约定。",
    "双方对合同履行中产生的争议应先行协商，协商不成的按合同约定的争议解决条款处理。",
]

FINANCE_SENTENCES = [
    "本报告由具有证券期货相关业务资格的会计师事务所依据企业会计准则审计。",
    "报告期内公司收入结构保持多元，最大单一客户收入占比未超过年度营业收入的百分之三十。",
    "公司货币资金充裕，未使用银行借款以外的有息负债，短期偿债能力较强。",
    "管理层对财务报告的编制负责，保证财务报表真实、完整，不存在重大遗漏。",
    "期后事项检查至审计报告日，未发现对财务报表产生重大影响的期后事项。",
    "公司应收账款主要来自政府与国有企事业单位客户，历史回款情况良好。",
]

TECH_SENTENCES = [
    "本方案采用成熟稳定的技术路线，关键组件均选用通过行业认证的主流产品。",
    "系统部署支持私有化交付，全部数据存储于客户自有环境，满足数据不出域要求。",
    "平台提供图形化运维界面，支持告警分级推送、工单流转与处理过程全程留痕。",
    "服务团队实行属地响应，接到故障通知后按约定时间到达现场并完成处置。",
    "本方案预留标准接口，可与采购人现有业务系统对接，不改变既有系统架构。",
    "交付文档包括部署手册、操作手册与测试报告，纸质与电子版各一套。",
]


def paragraph(rng: random.Random, bank: list[str], slots: dict[str, str], n: int = 4) -> str:
    return "".join(_sent(rng, bank, slots) for _ in range(n))
