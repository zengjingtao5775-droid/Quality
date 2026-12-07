"""Problem Card meanings and refresh display examples."""

# The refresh examples illustrate the display until a real schedule is connected.
DAILY_REFRESH_EXAMPLE = (
    ("08:30 07 Dec 2026 本地时间", "08:30 07 Dec 2026 Local Time"),
    ("每日", "Daily"),
)

WEEKLY_REFRESH_EXAMPLE = (
    ("13:30 06 Dec 2026 本地时间", "13:30 06 Dec 2026 Local Time"),
    ("每周（日）", "Weekly (Sunday)"),
)

NO_REFRESH_EXAMPLE = (
    ("—", "—"),
    ("—", "—"),
)

PROBLEM_CARD_INSTRUCTIONS = {
    "zx_dkl_rft": (
        (
            "迪卡侬验货有效初验记录中的首次通过比例。",
            "Share of valid Decathlon inspection records that passed first time.",
        ),
        *DAILY_REFRESH_EXAMPLE,
    ),
    "zx_pqc_rft": (
        (
            "根据成品检验发现的疵点数估算的通过率。",
            "Estimated end-of-line pass rate based on defect points found during finished-goods checks.",
        ),
        *WEEKLY_REFRESH_EXAMPLE,
    ),
    "zx_rpm": (
        (
            "客户数据快照中每售出一百万件产品的退货件数。",
            "Returned units per million units sold in the customer snapshot.",
        ),
        *WEEKLY_REFRESH_EXAMPLE,
    ),
    "zx_nqc": (
        (
            "客户数据快照中的质量问题成本（欧元）。",
            "Total customer non-quality cost in the snapshot, in EUR.",
        ),
        *WEEKLY_REFRESH_EXAMPLE,
    ),
    "zx_iv": (
        (
            "工厂售前内部质量反馈的去重单数。",
            "Number of distinct factory before-sale internal quality feedback cases.",
        ),
        *DAILY_REFRESH_EXAMPLE,
    ),
    "cmw_iqc_rpm": (
        (
            "CMW 每百万件来料的退货件数。",
            "Returned units per million units received by CMW.",
        ),
        *WEEKLY_REFRESH_EXAMPLE,
    ),
    "cmw_fqc_nc": (
        (
            "CMW 成品检验每件发现的疵点数，以百分比显示。",
            "Defect points per inspected CMW finished unit, shown as a percentage.",
        ),
        *WEEKLY_REFRESH_EXAMPLE,
    ),
    "fsd_rpm": (
        (
            "客户数据快照中 FSD 每百万销售件的退货件数。",
            "FSD returned units per million units sold in the customer snapshot.",
        ),
        *WEEKLY_REFRESH_EXAMPLE,
    ),
    "fsd_nqc": (
        (
            "客户数据快照中 FSD 的质量问题成本（欧元）。",
            "Total FSD customer non-quality cost in the snapshot, in EUR.",
        ),
        *WEEKLY_REFRESH_EXAMPLE,
    ),
    "fsd_inspection_nc": (
        (
            "FSD AQL 和 DKL 检验中发现不合格的产品比例。",
            "Share of units found nonconforming in FSD AQL and DKL inspections.",
        ),
        *WEEKLY_REFRESH_EXAMPLE,
    ),
    "tektro_rpm": (
        (
            "TEKTRO 每百万订单零部件的问题数。",
            "TEKTRO component issues per million ordered units.",
        ),
        *NO_REFRESH_EXAMPLE,
    ),
    "tektro_lab": (
        (
            "TEKTRO 有明确规格下限的实验室检验中不合格的比例。",
            "Share of TEKTRO lab checks with a defined lower specification limit that failed.",
        ),
        *WEEKLY_REFRESH_EXAMPLE,
    ),
    "bme_iv": (
        (
            "BME 产品的内部质量反馈。",
            "Internal quality feedback (Intern Voice) for BME products.",
        ),
        *NO_REFRESH_EXAMPLE,
    ),
}
