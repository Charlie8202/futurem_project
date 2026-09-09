import fs from "node:fs/promises";
import { SpreadsheetFile, Workbook } from "@oai/artifact-tool";
const outDir="C:/Users/user/futurem_project/outputs/pilot_shape_linkage_20260908";
const d=JSON.parse(await fs.readFile(`${outDir}/shape_pilot_data.json`,"utf8"));
const wb=Workbook.create();
const colors={navy:"#17365D",blue:"#4472C4",light:"#D9EAF7",pale:"#F3F6FA",border:"#C7D1DB",warn:"#FFF2CC",ok:"#E2F0D9"};
function col(n){let s="";while(n){n--;s=String.fromCharCode(65+n%26)+s;n=Math.floor(n/26);}return s;}
function baseSheet(name,title,note,headers,rows,widths,freeze=1){
 const sh=wb.worksheets.add(name); sh.showGridLines=false; const last=col(headers.length);
 sh.mergeCells(`A1:${last}1`); sh.getRange("A1").values=[[title]]; sh.getRange(`A1:${last}1`).format.fill=colors.navy; sh.getRange(`A1:${last}1`).format.font={bold:true,color:"#FFFFFF",size:16}; sh.getRange(`A1:${last}1`).format.rowHeight=30;
 sh.mergeCells(`A2:${last}2`); sh.getRange("A2").values=[[note]]; sh.getRange(`A2:${last}2`).format.fill=colors.light; sh.getRange(`A2:${last}2`).format.wrapText=true; sh.getRange(`A2:${last}2`).format.rowHeight=34;
 sh.getRange(`A4:${last}4`).values=[headers]; sh.getRange(`A4:${last}4`).format.fill=colors.blue; sh.getRange(`A4:${last}4`).format.font={bold:true,color:"#FFFFFF"}; sh.getRange(`A4:${last}4`).format.wrapText=true; sh.getRange(`A4:${last}4`).format.rowHeight=38;
 if(rows.length){sh.getRange(`A5:${last}${rows.length+4}`).values=rows; sh.getRange(`A4:${last}${rows.length+4}`).format.borders={preset:"all",style:"thin",color:colors.border}; for(let r=5;r<=rows.length+4;r++)if(r%2===0)sh.getRange(`A${r}:${last}${r}`).format.fill=colors.pale;}
 widths.forEach((w,i)=>sh.getRange(`${col(i+1)}:${col(i+1)}`).format.columnWidth=w); sh.freezePanes.freezeRows(4); sh.freezePanes.freezeColumns(freeze); return sh;
}
// Overview with two compact tables
const ov=wb.worksheets.add("대응_요약"); ov.showGridLines=false; ov.mergeCells("A1:E1"); ov.getRange("A1").values=[["Group 2·3·4 shape 대응 요약"]]; ov.getRange("A1:E1").format.fill=colors.navy; ov.getRange("A1:E1").format.font={bold:true,color:"#FFFFFF",size:16}; ov.getRange("A1:E1").format.rowHeight=30;
ov.mergeCells("A2:E2"); ov.getRange("A2").values=[["기준 제품명 M-25FR. 원본 코드는 보존하고 같은 로트의 코드 공존을 근거로 표준 shape를 확인했습니다."]]; ov.getRange("A2:E2").format.fill=colors.light; ov.getRange("A2:E2").format.wrapText=true;
ov.getRange("A4:E4").values=[d.coverage_headers]; ov.getRange("A4:E4").format.fill=colors.blue; ov.getRange("A4:E4").format.font={bold:true,color:"#FFFFFF"}; ov.getRange(`A5:E${d.coverage.length+4}`).values=d.coverage; ov.getRange(`A4:E${d.coverage.length+4}`).format.borders={preset:"all",style:"thin",color:colors.border};
ov.getRange("A9:B9").values=[d.mapping_summary_headers]; ov.getRange("A9:B9").format.fill=colors.blue; ov.getRange("A9:B9").format.font={bold:true,color:"#FFFFFF"}; ov.getRange(`A10:B${d.mapping_summary.length+9}`).values=d.mapping_summary; ov.getRange(`A9:B${d.mapping_summary.length+9}`).format.borders={preset:"all",style:"thin",color:colors.border}; ov.getRange("A:A").format.columnWidth=28; ov.getRange("B:B").format.columnWidth=38; ov.getRange("C:E").format.columnWidth=15; ov.freezePanes.freezeRows(4);
const s1=baseSheet("시범_요약","shape 반영 대표 로트 5개 특성표","집계키는 로트번호 + 설비코드 + 표준 shape입니다. 전체 0행은 수치 통계에서 제외하며 NG구분은 기록률입니다.",d.summary_headers,d.summary,[15,11,30,13,15,28,24,24,15,12,11,12,13,11,11,20,20,13,13,12,12,11,11,20,16,20,16,22,14,12,13,13,14,14],5); s1.getRange("O5:O9").setNumberFormat("0.0%"); s1.getRange("U5:U9").setNumberFormat("0.0%"); s1.getRange("AC5:AH9").setNumberFormat("0.00");
const mp=baseSheet("shape_대응표","Group 2·3·4 shape 대응표","G2 원본 코드와 동일 로트에서 나타난 G3·G4 코드를 근거로 표준 shape를 확정했습니다.",d.map_headers,d.mapping,[28,14,20,13,17,25,25,11,11,14,14,15,70],5); mp.getRange(`M5:M${d.mapping.length+4}`).format.wrapText=true;
const lk=baseSheet("연결_검증","대표 로트 검사 연결 검증","검사 반복행을 직접 결합하지 않고 로트·shape별 의뢰와 채취시각을 먼저 요약했습니다.",d.link_headers,d.links,[15,11,15,28,11,28,25,11,11,20,20,17,17,13,18],4);
const ms=baseSheet("측정값_통계","shape별 측정 공정값 통계","대표 로트 5개를 로트·설비·shape 단위로 집계했습니다. 전체 공정값 0행은 제외했습니다.",d.measure_headers,d.measured,[15,11,15,32,11,12,12,12,12,12,12,12,12,18],4); ms.getRange(`F5:N${d.measured.length+4}`).setNumberFormat("0.00");
const st=baseSheet("설정값_통계","shape별 압력 설정값 통계","서로 다른 shape는 합치지 않고 최초·최종·범위·변경 횟수를 계산했습니다.",d.setting_headers,d.settings,[15,11,15,25,11,12,12,12,12,11,11],4); st.getRange(`F5:I${d.settings.length+4}`).setNumberFormat("0.00");
const uc=baseSheet("확인필요","미대응 및 추가 확인 코드","G3만 확인된 G2 코드와 현재 G2 파일에 대응 코드가 없는 G3 shape를 보존했습니다.",d.unclear_headers,d.unclear,[11,28,18,24,45],2); uc.getRange(`A5:E${d.unclear.length+4}`).format.wrapText=true;
const rl=baseSheet("집계기준","shape 반영 집계 기준","전체 303개 로트로 확대하기 전에 적용할 기준입니다.",d.rule_headers,d.rules,[22,95],1); rl.getRange(`B5:B${d.rules.length+4}`).format.wrapText=true; rl.getRange(`A5:B${d.rules.length+4}`).format.autofitRows();
wb.recalculate();
const checks=[["대응_요약","A1:E16"],["시범_요약","A1:AH9"],["shape_대응표","A1:M18"],["연결_검증","A1:O14"],["측정값_통계","A1:N18"],["설정값_통계","A1:K18"],["확인필요","A1:E18"],["집계기준","A1:B16"]];
for(const [name,range] of checks){const x=await wb.inspect({kind:"table",range:`${name}!${range}`,include:"values,formulas",tableMaxRows:18,tableMaxCols:34,maxChars:7000}); console.log(x.ndjson); const img=await wb.render({sheetName:name,range,scale:1}); await fs.writeFile(`${outDir}/preview_${name}.png`,new Uint8Array(await img.arrayBuffer()));}
const errs=await wb.inspect({kind:"match",searchTerm:"#REF!|#DIV/0!|#VALUE!|#NAME\\?|#N/A|#NUM!|#NULL!|#SPILL!|#CALC!",options:{useRegex:true,maxResults:100},summary:"formula error scan"}); console.log(errs.ndjson);
const output=await SpreadsheetFile.exportXlsx(wb); await output.save(`${outDir}/시범_로트_특성표_shape반영_5개.xlsx`); console.log(JSON.stringify({output:`${outDir}/시범_로트_특성표_shape반영_5개.xlsx`}));
