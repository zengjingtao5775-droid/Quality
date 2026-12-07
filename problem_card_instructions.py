"""Definitions for the indicators displayed in the unified Problem Cards."""


PROBLEM_CARD_INSTRUCTIONS = {
    "zx_dkl_rft": (
        (
            "归属迪卡侬的有效初验记录中，首次通过记录数 ÷ 有效初验记录数 × 100%。",
            "First-pass records ÷ valid first-result records × 100%, for inspections attributed to Decathlon.",
        ),
        (
            "取筛选范围内最新有数据月，对比前一自然月。无有效分母时无法计算。",
            "Uses the latest month with data in the selection and compares it with the preceding calendar month. Requires a valid denominator.",
        ),
        (
            "简道云 ZX FQC 数据快照。数据随源快照更新。",
            "Jiandaoyun ZX FQC snapshot. Updated when a new source snapshot is loaded.",
        ),
    ),
    "zx_pqc_rft": (
        (
            "成品检验的 1 −（疵点数合计 ÷ 检验数量合计），以百分比显示。这是按疵点数估算的指标。",
            "100% × (1 − total defect points ÷ total inspected units) for finished-goods checks. This is a defect-point-based proxy.",
        ),
        (
            "取筛选范围内最新有数据月，对比前一自然月。无有效分母时无法计算。",
            "Uses the latest month with data in the selection and compares it with the preceding calendar month. Requires a valid denominator.",
        ),
        (
            "ZX PQC End of line data.xlsx，随源文件更新。",
            "ZX PQC End of line data.xlsx. Updated when the source file is replaced.",
        ),
    ),
    "zx_rpm": (
        (
            "每百万销售件的退货件数 = 退货数量合计 ÷ 销量合计 × 1,000,000。",
            "Returned units per million sold = total returned units ÷ total sold units × 1,000,000.",
        ),
        (
            "按所选产品范围汇总 N0 源快照。ZX 卡片比较 N−1 数据，自定义日期不适用。",
            "Uses the N0 source snapshot for the selected products. ZX cards compare with N−1 when available. Custom dates do not apply.",
        ),
        (
            "ZX 客户质量导出，随源快照更新。",
            "ZX customer quality export. Updated with the source snapshot.",
        ),
    ),
    "zx_nqc": (
        (
            "客户质量成本金额（EUR），按源数据中的 NQC 金额求和。",
            "Customer non-quality cost in EUR, summed from the source NQC amounts.",
        ),
        (
            "按所选产品范围汇总 N0 源快照。ZX 卡片比较 N−1 数据，自定义日期不适用。",
            "Uses the N0 source snapshot for the selected products. ZX cards compare with N−1 when available. Custom dates do not apply.",
        ),
        (
            "ZX 客户质量导出，随源快照更新。",
            "ZX customer quality export. Updated with the source snapshot.",
        ),
    ),
    "zx_iv": (
        (
            "工厂售前 Intern Voice 问题的去重反馈单数。",
            "Distinct Intern Voice feedback cases attributed to the factory before sale.",
        ),
        (
            "按所选日期及产品范围统计。源文件覆盖去年同期时计算同比。",
            "Uses the selected date and product scope. Year-over-year change requires source coverage for the prior-year period.",
        ),
        (
            "ZX intervoice.xlsx，随源文件更新。",
            "ZX intervoice.xlsx. Updated when the source file is replaced.",
        ),
    ),
    "cmw_iqc_rpm": (
        (
            "每百万来料件的退货数 = 来料退货数量合计 ÷ 来料数量合计 × 1,000,000。",
            "Returned units per million incoming units = total IQC returns ÷ total incoming units × 1,000,000.",
        ),
        (
            "按所选日期及产品范围汇总。",
            "Aggregated over the selected date and product scope.",
        ),
        (
            "BME 工厂 Excel，随源文件更新。",
            "BME factory workbook. Updated when the source file is replaced.",
        ),
    ),
    "cmw_fqc_nc": (
        (
            "成品疵点数合计 ÷ 检验数量合计，按百分比显示。用于看单位检验量的疵点密度。",
            "Total finished-goods defect points ÷ total inspected units, formatted as a percentage. It measures defect-point density.",
        ),
        (
            "按所选日期及产品范围汇总。",
            "Aggregated over the selected date and product scope.",
        ),
        (
            "BME 工厂 Excel，随源文件更新。",
            "BME factory workbook. Updated when the source file is replaced.",
        ),
    ),
    "fsd_rpm": (
        (
            "每百万销售件的退货件数 = 退货数量合计 ÷ 销量合计 × 1,000,000。",
            "Returned units per million sold = total returned units ÷ total sold units × 1,000,000.",
        ),
        (
            "按 FSD Item 与 Decathlon Model 的精确映射选择产品，每个 Model 计一次。自定义日期不适用。",
            "Selects products using exact FSD Item-to-Decathlon Model links and counts each model once. Custom dates do not apply.",
        ),
        (
            "BME 客户质量导出和 FSD 产品映射，随源快照更新。",
            "BME customer export and FSD product mapping. Updated with the source snapshot.",
        ),
    ),
    "fsd_nqc": (
        (
            "按选中产品汇总 N0 客户质量成本金额（EUR）。",
            "Sum of N0 customer non-quality cost in EUR for the selected products.",
        ),
        (
            "按 FSD Item 与 Decathlon Model 的精确映射选择产品，每个 Model 计一次。自定义日期不适用。",
            "Selects products using exact FSD Item-to-Decathlon Model links and counts each model once. Custom dates do not apply.",
        ),
        (
            "BME 客户质量导出和 FSD 产品映射，随源快照更新。",
            "BME customer export and FSD product mapping. Updated with the source snapshot.",
        ),
    ),
    "fsd_inspection_nc": (
        (
            "FSD 的 AQL 与 DKL 检验中，不良数量合计 ÷ 检验数量合计 × 100%。",
            "Total nonconforming quantity ÷ total inspected quantity × 100% across FSD AQL and DKL checks.",
        ),
        (
            "按所选日期及产品范围汇总。",
            "Aggregated over the selected date and product scope.",
        ),
        (
            "BME 工厂 Excel，随源文件更新。",
            "BME factory workbook. Updated when the source file is replaced.",
        ),
    ),
    "tektro_rpm": (
        (
            "零部件客户问题相对订单量的每百万件指标。当前缺少订单量分母，显示 —。",
            "Customer component issues per million ordered units. The order quantity denominator is unavailable, so the card displays —.",
        ),
        (
            "供 TEKTRO 零部件使用。现阶段未计算期间值。",
            "Applies to TEKTRO components. No period value is currently calculated.",
        ),
        (
            "等待可与产品匹配的订单量数据。",
            "Requires order quantities linked to the products.",
        ),
    ),
    "tektro_lab": (
        (
            "使用有明确规格下限的 LAB 检验记录，不合格数 ÷ 检验数 × 100%。",
            "Failed checks ÷ inspected checks × 100% for LAB records with a defined lower specification limit.",
        ),
        (
            "按所选日期及产品范围汇总。",
            "Aggregated over the selected date and product scope.",
        ),
        (
            "BME 工厂 Excel，随源文件更新。",
            "BME factory workbook. Updated when the source file is replaced.",
        ),
    ),
    "bme_iv": (
        (
            "BME Intern Voice（内部质量反馈）。目前缺少可关联 CC / Model 的 IV 数据，显示 —。",
            "BME Intern Voice (internal quality feedback). The card displays — until an IV source is linked to CC or Model.",
        ),
        (
            "BME 范围，现阶段未计算期间值。",
            "Applies to BME. No period value is currently calculated.",
        ),
        (
            "等待可关联产品的 IV 数据源。",
            "Requires an IV source linked to products.",
        ),
    ),
}
