// 嘉立创EDA CLI 的 invoke 函数体。仅由 probe.py 对新复制的测试工程调用。
if (!await eda.dmt_Project.waitForReady(undefined, 20000)) throw Error("工程未就绪");
const sheets = await eda.dmt_Schematic.getAllSchematicsInfo();
const sheet = sheets[0];
if (sheets.length !== 1 || sheet.name !== "Schematic1" ||
    sheet.page?.length !== 1 || sheet.page[0].name !== "P1") {
    throw Error("需要只有 Schematic1 / P1 的空白工程副本");
}
const page = { projectId: sheet.parentProjectUuid, schematicName: sheet.name, pageName: "P1" };
const component = eda.sch_SourcePrimitiveComponent;
function checked(result) {
    if (!result.ok) throw Error(JSON.stringify(result.error));
    return result.value;
}

if (__CLI__.args.action === "export") {
    const tab = await eda.dmt_EditorControl.openDocument(sheet.page[0].uuid);
    if (!tab || !await eda.dmt_EditorControl.waitForDocumentReady(tab)) throw Error("图页未就绪");
    const state = await eda.sch_Document.waitForAllDocsConsistent();
    if (!state.ok) throw Error("画布与工程数据尚未一致");
    const file = await eda.sch_ManufactureData.getNetlistFile("RC", ESYS_NetlistType.JLCEDA_PRO);
    if (!file) throw Error("网表导出失败");
    return { drc: await eda.sch_Drc.check(true, false, false), netlist: await file.text() };
}

if (__CLI__.args.action !== "place") throw Error("未知操作");
const libraryUuid = await eda.lib_LibrariesList.getSystemLibraryUuid();
if (!libraryUuid) throw Error("系统库不可用");
const parts = [
    ["R1", "C22961", "0603WAF2203T5E", "220kΩ", 475, "220000Ω"],
    ["C1", "C1671", "CL10C470JB8NNNC", "47pF", 385, "0.047nF"],
];
// 先查完整个清单。查找超时、重号或库值有变化时均停止。
for (const [designator, id, name, value] of parts) {
    const prior = await component.get({ ...page, designator });
    if (prior.ok || prior.error?.code !== "PRIMITIVE_NOT_FOUND") throw Error("请检查 " + designator);
    const device = await eda.lib_Device.getByLcscIds(id, libraryUuid);
    if (device?.name !== name || device.otherProperty["Supplier Part"] !== id ||
        device.otherProperty.Value !== value) throw Error("库参数与预期不符 " + id);
}
// update 会整表覆盖业务属性。只排除客户端维护的结构字段，其余属性必须不变。
const reserved = new Set([
    "Symbol", "SymbolName", "Device", "DeviceName", "Devices",
    "Footprint", "FootprintName", "Footprints", "Unique ID",
]);
async function checkEdit(primitiveId, original, equivalent) {
    const target = { ...page, primitiveId };
    const before = checked(await component.get(target)).properties;
    if (before.Value !== original) throw Error("放置后的器件值不符");
    const props = Object.fromEntries(Object.entries(before).filter(([k]) => !reserved.has(k)));
    for (const Value of [equivalent, original]) {
        checked(await component.update({ ...target, properties: { ...props, Value } }));
        const after = checked(await component.get(target)).properties;
        if (after.Value !== Value || Object.keys(before).some(k => k !== "Value" && before[k] !== after[k])) {
            throw Error("属性回读不符 " + before.Designator);
        }
    }
}
const pins = {};
for (const [designator, , name, value, y, equivalent] of parts) {
    const { primitiveId } = checked(await component.add({
        ...page, libraryUuid, name, designator, x: 560, y,
    }));
    await checkEdit(primitiveId, value, equivalent);
    const geometry = checked(await eda.sch_SourcePin.getGeometry({ ...page, primitiveId }));
    for (const p of geometry) pins[designator + "." + p.pinNumber] = [p.x, p.y];
}
for (const [number, net, x] of [["1", "RC_IN", 455], ["2", "RC_OUT", 665]]) {
    const r = pins["R1." + number], c = pins["C1." + number];
    const line = [r, [x, r[1]], [x, c[1]], c];
    const wire = checked(await eda.sch_SourcePrimitiveWire.add({ ...page, net, line }));
    if (wire.net !== net) throw Error("网络名不符 " + net);
}
const saved = checked(await eda.sch_SourceDocument.waitForPersistReady({
    projectId: page.projectId, timeoutMs: 45000,
}));
if (saved.notApplicable || saved.pendingDocs?.length) throw Error("本地落盘未确认");
return { persisted: true };
