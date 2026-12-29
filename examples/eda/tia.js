// lceda-pro invoke 的异步函数体。外部数据只通过 --args，写入对象只能是本轮本地副本。
const a = __CLI__.args;
const {action, path, sheetId, pageId, spec} = a;
const comp = eda.sch_SourcePrimitiveComponent;
const doc = eda.sch_SourceDocument;
const canvas = eda.sch_PrimitiveComponent;
function requireTrue(value, message) {
    if (!value) throw Error(message);
}
function checked(result) {
    requireTrue(result?.ok === true && result.value != null, JSON.stringify(result?.error || result));
    return result.value;
}
const project = eda.dmt_Project;
if (!await project.waitForReady(path, 4000)) {
    if (action === "ready") return {ready:false};
    throw Error("目标文件夹工程未就绪");
}
const sheets = await eda.dmt_Schematic.getAllSchematicsInfo();
const sheet = sheets.find(s => s.uuid === sheetId && s.name === "Schematic1");
const target = sheet?.page?.find(p => p.uuid === pageId && p.name === "P1");
if (action === "ready" && !sheets.length) return {ready:false};
requireTrue(sheets.length === 1 && target && sheet.page.length === 1, "工程或图页标识不符");
const projectId = sheet.parentProjectUuid;
const page = {projectId, schematicName:sheet.name, pageName:target.name};
requireTrue(projectId && eda.sys_Environment.isClient() && eda.sys_Environment.isHalfOfflineMode(),
            "要求半离线本地客户端");
const state = () => doc.getPersistState({projectId}).then(checked);
const clean = s => s.isFolder === true && !s.pendingDocs.length && s.pendingManifest === false && !s.lastError;
const initial = await state();
requireTrue(initial.isFolder, "禁止云端工程");
if (action === "ready") return {ready:true, projectId, sheetId, pageId};
requireTrue(a.projectId === projectId, "工程已切换");
if (action === "state") return {ok:true, persisted:clean(initial), pending:initial.pendingDocs.length};
requireTrue(clean(initial), "工程有未落盘数据");
async function persist() {
    const barrier = checked(await doc.waitForPersistReady({projectId, timeoutMs:45000}));
    const final = await state();
    requireTrue(!barrier.notApplicable && !barrier.pendingDocs.length && clean(final),
                "本地落盘未完成 " + JSON.stringify({barrier, final}));
    return {barrier, final, persisted:true};
}
async function consistent() {
    const result = await eda.sch_Document.waitForAllDocsConsistent({timeoutMs:45000});
    const current = await eda.dmt_Schematic.getCurrentSchematicPageInfo();
    requireTrue(result.ok && current?.uuid === pageId, "原理图画布尚未一致或活动页错误");
    return result;
}
const tab = await eda.dmt_EditorControl.openDocument(pageId);
requireTrue(tab && await eda.dmt_EditorControl.waitForDocumentReady(tab, 30000), "图页未就绪");
const sync = await consistent();
const ids = await canvas.getAllPrimitiveId("part");
const frames = await canvas.getAllPrimitiveId("sheet");
requireTrue((await canvas.getAllPrimitiveId()).length === ids.length + frames.length && frames.length <= 1,
            "存在未审查的图框、端口或其它元件");
const base = {ok:true, runtime:eda.sys_Environment.getEditorCurrentVersion(), sheetId, pageId, sync};
const details = async query => checked(await comp.get({...page, ...query}));
const geometry = async primitiveId => checked(await eda.sch_SourcePin.getGeometry({...page, primitiveId}));
async function readParts() {
    const rows = [];
    for (const primitiveId of ids) {
        const v = await details({primitiveId});
        const props = {...v.properties};
        const pads = {};
        if (props.Footprint) {
            const fp = await eda.lib_Footprint.get(props.Footprint, "project");
            requireTrue(fp?.name, "工程库封装缺失 " + v.designator);
            props.FootprintName = fp.name;
            const g = await eda.lib_Footprint.getGeometry(props.Footprint, "project");
            requireTrue(g?.pads?.length, "工程库焊盘缺失 " + v.designator);
            for (const pad of g.pads) {
                requireTrue(!Object.hasOwn(pads,pad.padNumber), "重复焊盘 " + v.designator);
                pads[pad.padNumber] = [pad.x,pad.y];
            }
        }
        const symbol = await eda.lib_Symbol.get(props.Symbol, "project");
        const pins = await geometry(primitiveId);
        const terminals = await canvas.getAllPinsByPrimitiveId(primitiveId);
        requireTrue(terminals?.length === pins.length &&
                    terminals.every(p => typeof p.noConnected === "boolean") &&
                    terminals.map(p => p.pinNumber).sort().join() === pins.map(p => p.pinNumber).sort().join(),
                    "画布与 Source 引脚不一致或缺少 NC 状态 " + v.designator);
        const active_nc = terminals.filter(p => p.noConnected).map(p => p.pinNumber);
        rows.push({props, symbol:symbol?.name, pads, active_nc, pins:pins.map(p => p.pinNumber),
                   pin_names:Object.fromEntries(pins.map(p => [p.pinNumber, p.pinName])),
                   geometry:pins, x:v.x, y:v.y, rotation:v.rotation, mirror:v.mirror});
    }
    return rows;
}
async function drc() {
    const strict = await eda.sch_Drc.check(true,false,false);
    const issues = await eda.sch_Drc.check(true,false,true);
    requireTrue(typeof strict === "boolean" && Array.isArray(issues), "DRC 未返回有效结果");
    return {strict, issues};
}
if (action === "export") {
    const readback = await readParts();
    const out = eda.sch_ManufactureData;
    const file = await out.getNetlistFile("TIA", ESYS_NetlistType.JLCEDA_PRO);
    const png = await out.getPngFile("TIA", {width:2300});
    requireTrue(file?.size && png?.size, "网表或预览缺失");
    const bytes = new Uint8Array(await png.arrayBuffer());
    let raw = "";
    for (let i=0; i<bytes.length; i+=16384) raw += String.fromCharCode(...bytes.subarray(i, i+16384));
    return {...base, readback, drc:await drc(), netlist:await file.text(), png:btoa(raw)};
}
if (["place","blank"].includes(action)) {
    requireTrue(!ids.length && !(await eda.sch_PrimitiveWire.getAll()).length &&
                !(await eda.sch_PrimitiveText.getAll()).length, "模板非空");
    if (action === "blank") return {...base, drc:await drc()};
}
const reserved = new Set(["Symbol","SymbolName","Device","DeviceName","Devices",
                          "Footprint","FootprintName","Footprints","Unique ID"]);
async function update(ref, changes) {
    const before = await details({designator:ref});
    const props = Object.fromEntries(Object.entries(before.properties).filter(([k]) => !reserved.has(k)));
    const target = {...page, primitiveId:before.primitiveId};
    const result = checked(await comp.update({...target, properties:{...props, ...changes}}));
    const after = await details({primitiveId:before.primitiveId});
    const want = {...before.properties, ...changes};
    requireTrue(result.primitiveId === before.primitiveId &&
                Object.keys(want).every(k => after.properties[k] === want[k]), "属性回读错误 " + ref);
}
if (["fault","edit","restore"].includes(action)) {
    requireTrue(spec.case === "S0" && ids.length === 5, "只在 S0 专用副本上编辑");
    const r = await details({designator:"R1"});
    const c = await details({designator:"C1"});
    const restore = action === "restore";
    requireTrue(r.properties.Value === (restore ? "220000Ω" : "220kΩ") &&
                c.properties.Value === (restore ? "500fF" : "0.5pF"), "编辑起始值不符");
    let removed;
    if (action === "fault") {
        const pin = r.pins.find(p => p.pinNumber === "1");
        requireTrue(pin, "无 R1.1");
        // removePinWires 会删除整个 WIRE 组。这里仅移除与 R1.1 相接的一段。
        const api = eda.sch_PrimitiveWire;
        const groups = (await api.getAll()).filter(w => w.getState_Net() === "SUM");
        requireTrue(groups.length === 1, "SUM 导线组不唯一");
        const [group] = groups;
        // 4.1.128 的 getState_Line 返回每四个数一段的扁平数组。
        const raw = group.getState_Line();
        requireTrue(raw.length === 24 && raw.every(Number.isFinite), "非 F5.1 的 SUM 线段");
        const segments = Array.from({length:6}, (_,i) => raw.slice(i*4,i*4+4));
        const touches = ([x,y,u,v]) => (x === pin.x && y === pin.y) || (u === pin.x && v === pin.y);
        const kept = segments.filter(s => !touches(s));
        requireTrue(kept.length === 5, "R1.1 不是单独支线");
        const id = group.getState_PrimitiveId();
        const started = Date.now();
        const changed = await api.modify(id,{line:kept, net:"SUM"});
        requireTrue(changed, "未修改 SUM 线组");
        await consistent();
        requireTrue(await eda.sch_Document.save(), "未保存 SUM 编辑");
        // 画布保存返回时可能还未入落盘队列。必须看到本次的新时间戳。
        while (((await state()).lastPersistAt || 0) < started) {
            requireTrue(Date.now() - started < 15000, "未观察到 SUM 编辑落盘");
            await new Promise((resolve,reject) => {
                if (!eda.sys_Timer.setTimeoutTimer("F5-"+projectId,250,resolve,true)) {
                    reject(Error("等待落盘的定时器不可用"));
                }
            });
        }
        const all = await api.getAll();
        const after = all.filter(w => w.getState_Net() === "SUM");
        requireTrue(after.length === 1, "编辑后 SUM 导线组丢失或分裂 " +
                    JSON.stringify(all.map(w => [w.getState_Net(),w.getState_Line()])));
        removed = {ref:"R1.1", segment:segments.find(touches), before:raw, after:after[0].getState_Line()};
    } else {
        await update("R1", {Value:restore ? "220kΩ" : "220000Ω"});
        await update("C1", {Value:restore ? "0.5pF" : "500fF"});
    }
    return {...base, removed, ...await persist()};
}
requireTrue(action === "place", "未知写入操作");
const s3 = spec.case === "S3_300", s0 = spec.case === "S0";
const lib = await eda.lib_LibrariesList.getSystemLibraryUuid();
requireTrue(lib, "系统库不可用");
// 逐件核对本次库数据。纯符号只复用图形，不写入图形来源的器件或封装。
const inventory = {};
for (const [ref, part] of Object.entries(spec.parts)) {
    const t = await eda.lib_Device.getByLcscIds(part.lookup, lib);
    const p = t?.otherProperty;
    requireTrue(t?.name === part.library_name && p["Supplier Part"] === part.lookup &&
                p["Manufacturer Part"] === part.library_name, "查无精确器件 " + part.lookup);
    const symbol = await eda.lib_Symbol.getGeometry(t.symbol.uuid, t.symbol.libraryUuid);
    const same = numbers => numbers.sort().join(",") === Object.keys(part.pins).sort().join(",");
    requireTrue(symbol && same(symbol.pins.map(v => v.pinNumber)) &&
                symbol.pins.every(v => part.pin_names[v.pinNumber] === v.pinName), "符号脚位不符 " + ref);
    let footprint;
    if (!part.symbol_only) {
        for (const [k,v] of Object.entries(part.props)) {
            if (k !== "FootprintName" && k !== "Add into BOM") requireTrue(p[k] === v, ref+" "+k+" 不符");
        }
        footprint = await eda.lib_Footprint.getGeometry(t.footprint.uuid, t.footprint.libraryUuid);
        requireTrue(footprint && same(footprint.pads.map(v => v.padNumber)) &&
                    footprint.pads.every(p => part.pads[p.padNumber][0] === p.x &&
                                              part.pads[p.padNumber][1] === p.y), "焊盘不符 " + ref);
    }
    inventory[ref] = {symbol, footprint, lookup:part.lookup, name:t.name, symbolRef:t.symbol};
}
const layout = {
    D1:[300,410,s3 ? 0 : 180], U1:[560,400,0], R1:[560,540,0],
    C1:[560,630,inventory.C1.symbol.pins.find(p => p.pinNumber === "1").x > 0 ? 180 : 0],
    J1:[930,415,0],
};
const pins = {};
for (const [ref,[x,y,rotation]] of Object.entries(layout)) {
    const item = spec.parts[ref], t = inventory[ref];
    let id;
    if (item.symbol_only) {
        const {uuid,libraryUuid} = t.symbolRef;
        const obj = await canvas.create({libraryType:"2",uuid,libraryUuid},x,y,undefined,rotation,false,false,true);
        requireTrue(obj, "符号创建失败");
        id = obj.getState_PrimitiveId();
        const changed = await canvas.modify(id,{designator:ref,name:item.props.Name});
        requireTrue(changed && await eda.sch_Document.save(), "通用符号未保存");
        await persist();
    } else {
        const placed = checked(await comp.add({...page, libraryUuid:lib, name:t.name,
                                              designator:ref, x,y,rotation,mirror:false}));
        id = placed.primitiveId;
        if (ref === "R1" && (await details({primitiveId:id})).properties.Name !== "={Value}") {
            await update(ref, {Name:"={Value}"});
        }
        if (item.props["Add into BOM"] === "no") await update(ref, {"Add into BOM":"no"});
    }
    const v = await details({primitiveId:id});
    requireTrue(v.designator === ref && v.x === x && v.y === y &&
                v.rotation === rotation && !v.mirror, "放置姿态不符 " + ref);
    const actual = await geometry(id);
    for (const pin of actual) {
        const original = t.symbol.pins.find(p => p.pinNumber === pin.pinNumber);
        const sign = rotation ? -1 : 1;
        requireTrue(original && pin.x === x + sign*original.x && pin.y === y + sign*original.y,
                    "几何变换不符 " + ref);
        pins[ref+"."+pin.pinNumber] = [pin.x,pin.y];
    }
}
// 源接口分次添加的导线即使重合也可能独立分网。用画布合并同一组。
await persist();
await consistent();
requireTrue((await canvas.getAllPrimitiveId("part")).length === 5, "画布器件未同步");
for (const [designator, x, y] of [["U1",595,360], ["D1",265,450]]) {
    const {primitiveId} = await details({designator});
    checked(await comp.updateAttribute({...page,primitiveId,key:"Name",x,y,rotation:0,valueVisible:true}));
}
await persist();
await consistent();
// 独立布图。源坐标 Y 向上，单位 10 mil。各 T 点显式分段，R1.1 留单独可删除的横线。
const wires = [];
async function wire(net, ...line) {
    const result = await eda.sch_PrimitiveWire.create(line.flat(), net || undefined);
    const id = result?.getState_PrimitiveId();
    requireTrue(id && (!net || result.getState_Net() === net), "导线或网名错误 " + net);
    wires.push({net,line,id});
}
const P = key => pins[key];
const left = y => [410,y], right = y => [720,y];
await wire("VDD",[190,410],P(s3?"D1.1":"D1.2"));
await wire("SUM",P(s3?"D1.3":"D1.1"),left(410),P("U1.4"));
await wire("",left(410),left(540),left(630),P("C1.1"));
await wire("",left(540),P("R1.1"));
await wire("OUT",P("U1.1"),right(400),P("J1.4"));
await wire("",right(400),right(540),right(630),P("C1.2"));
await wire("",right(540),P("R1.2"));
await wire("VDD",P("U1.5"),[560,495]);
await wire("GND",P("U1.2"),[560,290]);
await wire("VREF",[365,315],[465,315],[465,390],P("U1.3"));
await wire("VDD",[790,535],[890,535],[890,430],P("J1.1"));
await wire("VREF",[790,475],[855,475],[855,420],P("J1.2"));
await wire("GND",[765,410],P("J1.3"));
for (const i of [1,4]) {
    requireTrue(wires[i].id === wires[i+1].id && wires[i].id === wires[i+2].id, "反馈分网");
}
const title = s0 ? "S0    /    合成案例 B    /    300 K" :
    s3 ? "S3_300    /    850 nm    /    25 °C" : spec.case+"    /    1550 nm    /    25 °C";
const labels = [
    [140,740,"OptoEDA    /    PIN 跨阻放大器      "+title],
    [140,705,s0 ? "合成验证    D1、U1 仅用于连通演示。BPW34S-Z 不适用于 1550 nm。" :
        s3 ? "条件评审    目标 S5971。外壳屏蔽接法及 TO-18 封装待核，禁止投板。" :
        "条件评审    目标 G15553-003C。D1 为通用符号，端号由项目定义，封装待核。"],
    [145,535,"01    光电输入"],
    [145,505,"光电流 K → A，光增强时输出下降"],
    [240,355,s3 ? "1 K     3 A     2 Case 待核" : "2 K (C)                 1 A"],
    [790,635,"02    反馈支路"],
    [790,608,"C1 只装外接 Cf，R1 为 Rf"],
    [790,585,"寄生 "+(spec.case === "S1_parasitic" ? "0.2" : "0.1")+" pF 仅用于模型"],
    [145,250,"VDD   +5 V        VREF   低阻 2.5 V        GND   0 V"],
    [145,222,"OUT 对地外接 10 kΩ ∥ 5 pF，仅加载一次"],
    [145,194,"零光基准    |Vout − Vdark| ≤ 2 V，瞬态另核"],
    [800,325,"03    外部接口  J1"],
    [800,290,"1   +5 V         2   VREF"],
    [800,267,"3   GND          4   OUT"],
];
requireTrue(await eda.sch_Document.save(), "导线保存失败");
await persist();
// 4.1.128 的画布 create 文本缺少 strikeout。使用带完整格式字段的 Source 接口。
for (const [x,y,text] of labels) {
    const result = checked(await eda.sch_SourcePrimitiveText.add({...page,x,y,text}));
    requireTrue(result.primitiveId, "文字创建失败");
}
return {...base, inventory, layout, pins, wires, labels, ...await persist()};
