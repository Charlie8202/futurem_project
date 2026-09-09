import fs from "node:fs/promises";
import { SpreadsheetFile, Workbook } from "@oai/artifact-tool";

const outDir = "C:/Users/user/futurem_project/outputs/pilot_lot_features_20260908";
const data = JSON.parse(await fs.readFile(`${outDir}/pilot_data.json`, "utf8"));
const wb = Workbook.create();
const navy = "#17365D";
const blue = "#4472C4";
const light = "#D9EAF7";
const pale = "#F3F6FA";
const border = "#C7D1DB";

function colLetter(n) {
  let s = "";
  while (n > 0) { n--; s = String.fromCharCode(65 + (n % 26)) + s; n = Math.floor(n / 26); }
  return s;
}
function buildSheet(name, title, note, headers, rows, widths, freezeCols=1) {
  const sh = wb.worksheets.add(name);
  sh.showGridLines = false;
  const last = colLetter(headers.length);
  sh.mergeCells(`A1:${last}1`);
  sh.getRange("A1").values = [[title]];
  sh.getRange(`A1:${last}1`).format.fill = navy;
  sh.getRange(`A1:${last}1`).format.font = { bold: true, color: "#FFFFFF", size: 16 };
  sh.getRange(`A1:${last}1`).format.rowHeight = 30;
  sh.mergeCells(`A2:${last}2`);
  sh.getRange("A2").values = [[note]];
  sh.getRange(`A2:${last}2`).format.fill = light;
  sh.getRange(`A2:${last}2`).format.font = { color: "#1F1F1F", size: 10 };
  sh.getRange(`A2:${last}2`).format.wrapText = true;
  sh.getRange(`A2:${last}2`).format.rowHeight = 34;
  sh.getRange(`A4:${last}4`).values = [headers];
  sh.getRange(`A4:${last}4`).format.fill = blue;
  sh.getRange(`A4:${last}4`).format.font = { bold: true, color: "#FFFFFF" };
  sh.getRange(`A4:${last}4`).format.wrapText = true;
  sh.getRange(`A4:${last}4`).format.rowHeight = 36;
  if (rows.length) {
    sh.getRange(`A5:${last}${rows.length+4}`).values = rows;
    sh.getRange(`A4:${last}${rows.length+4}`).format.borders = { preset: "all", style: "thin", color: border };
    for (let r=5; r<=rows.length+4; r++) if (r % 2 === 0) sh.getRange(`A${r}:${last}${r}`).format.fill = pale;
    sh.getRange(`A5:${last}${rows.length+4}`).format.verticalAlignment = "center";
  }
  widths.forEach((w,i) => sh.getRange(`${colLetter(i+1)}:${colLetter(i+1)}`).format.columnWidth = w);
  sh.freezePanes.freezeRows(4);
  sh.freezePanes.freezeColumns(freezeCols);
  return sh;
}

const s1=buildSheet("시범_요약","대표 로트 5개 시범 특성표","전체 공정값이 모두 0인 행은 일반 수치 통계에서 제외했습니다. NG구분은 불량률이 아니라 기록률입니다.",data.summary_headers,data.summary,[15,11,11,31,10,12,13,12,20,20,13,12,12,13,14,12,13,13,12,12,15,14,13,14,12,13,13,14,14],4);
s1.getRange("H5:H9").setNumberFormat("0.0%");
s1.getRange("T5:T9").setNumberFormat("0.0%");
s1.getRange("K5:K9").setNumberFormat("0.00");
s1.getRange("X5:AC9").setNumberFormat("0.00");

const s2=buildSheet("측정값_통계","측정 공정값 상세 통계","대표 로트별 측정값 통계입니다. 유효행수는 전체 공정값 0행을 제외한 뒤의 기록 수입니다.",data.measure_headers,data.measured,[15,32,11,13,13,12,12,12,12,12,12,17],2);
s2.getRange(`D5:L${data.measured.length+4}`).setNumberFormat("0.00");

const s3=buildSheet("설정값_통계","압력 설정값 상세 통계","저압 단계 1~6과 고압출력압 설정값의 최초·최종·범위·변경 횟수입니다.",data.setting_headers,data.settings,[15,25,11,12,12,12,12,11,11],2);
s3.getRange(`D5:G${data.settings.length+4}`).setNumberFormat("0.00");

const ruleHeaders=["구분","적용 기준"];
const s4=buildSheet("집계기준","시범 집계 기준","전체 로트 확대 전에 검토할 집계 규칙입니다.",ruleHeaders,data.rules,[22,90],1);
s4.getRange(`B5:B${data.rules.length+4}`).format.wrapText = true;
s4.getRange(`A5:B${data.rules.length+4}`).format.autofitRows();

wb.recalculate();
for (const [sheetName, range] of [["시범_요약","A1:AC9"],["측정값_통계","A1:L20"],["설정값_통계","A1:I20"],["집계기준","A1:B15"]]) {
  const check=await wb.inspect({kind:"table",range:`${sheetName}!${range.split('!').pop()}`,include:"values,formulas",tableMaxRows:20,tableMaxCols:30,maxChars:7000});
  console.log(check.ndjson);
  const img=await wb.render({sheetName,range,scale:1});
  const bytes=new Uint8Array(await img.arrayBuffer());
  await fs.writeFile(`${outDir}/preview_${sheetName}.png`,bytes);
}
const errors=await wb.inspect({kind:"match",searchTerm:"#REF!|#DIV/0!|#VALUE!|#NAME\\?|#N/A|#NUM!|#NULL!|#SPILL!|#CALC!",options:{useRegex:true,maxResults:100},summary:"formula error scan"});
console.log(errors.ndjson);
const output=await SpreadsheetFile.exportXlsx(wb);
await output.save(`${outDir}/시범_로트_특성표_5개.xlsx`);
console.log(JSON.stringify({output:`${outDir}/시범_로트_특성표_5개.xlsx`}));
