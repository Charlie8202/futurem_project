import fs from "node:fs/promises";
import { SpreadsheetFile, Workbook } from "@oai/artifact-tool";

const args=Object.fromEntries(process.argv.slice(2).map(value=>{const i=value.indexOf("=");return i<0?[value,true]:[value.slice(0,i),value.slice(i+1)];}));
if(!args["--input-json"]||!args["--output-xlsx"]) throw new Error("--input-json=... --output-xlsx=... 가 필요합니다.");
const d=JSON.parse(await fs.readFile(args["--input-json"],"utf8"));
const wb=Workbook.create();
const isAll=d.scope?.mode==="all";
const C={navy:"#17365D",blue:"#4472C4",light:"#D9EAF7",pale:"#F3F6FA",border:"#C7D1DB"};
function col(n){let s="";while(n){n--;s=String.fromCharCode(65+n%26)+s;n=Math.floor(n/26);}return s;}
function table(name,title,note,headers,rows,widths,freeze=1){
 const sh=wb.worksheets.add(name),last=col(headers.length);sh.showGridLines=false;
 sh.mergeCells(`A1:${last}1`);sh.getRange("A1").values=[[title]];sh.getRange(`A1:${last}1`).format.fill=C.navy;sh.getRange(`A1:${last}1`).format.font={bold:true,color:"#FFFFFF",size:16};sh.getRange(`A1:${last}1`).format.rowHeight=30;
 sh.mergeCells(`A2:${last}2`);sh.getRange("A2").values=[[note]];sh.getRange(`A2:${last}2`).format.fill=C.light;sh.getRange(`A2:${last}2`).format.wrapText=true;sh.getRange(`A2:${last}2`).format.rowHeight=34;
 sh.getRange(`A4:${last}4`).values=[headers];sh.getRange(`A4:${last}4`).format.fill=C.blue;sh.getRange(`A4:${last}4`).format.font={bold:true,color:"#FFFFFF"};sh.getRange(`A4:${last}4`).format.wrapText=true;sh.getRange(`A4:${last}4`).format.rowHeight=40;
 if(rows.length){sh.getRange(`A5:${last}${rows.length+4}`).values=rows;sh.getRange(`A4:${last}${rows.length+4}`).format.borders={preset:"all",style:"thin",color:C.border};for(let r=5;r<=rows.length+4;r++)if(r%2===0)sh.getRange(`A${r}:${last}${r}`).format.fill=C.pale;}
 widths.forEach((width,index)=>sh.getRange(`${col(index+1)}:${col(index+1)}`).format.columnWidth=width);sh.freezePanes.freezeRows(4);sh.freezePanes.freezeColumns(freeze);return sh;
}

table("파일_요약","Group 1 혼련 파일 요약","단일·복수·미정·공란 로트 기록을 구분한 결과입니다.",d.coverage_headers,d.coverage,[30,22,13,14,14,16,11,13],2);
if(d.verification){const vr=table("검증_요약",isAll?"Group 1 전체 로트 검증":"Group 1 시범 로트 독립 재현 검증","원본 Excel을 별도로 다시 읽어 집계 결과와 비교했습니다.",d.verification_headers,d.verification,[34,12,72],1);vr.getRange(`A5:C${d.verification.length+4}`).format.wrapText=true;}
const sl=table(isAll?"분석_범위":"선정_로트",isAll?"Group 1 전체 분석 범위":"Group 1 대표 로트 5개",isAll?"단일 로트와 복수 로트 연결 대상을 모두 포함합니다.":"행 수, 설비 사용 및 Group 2 연결 상태를 대표하도록 선정했습니다.",d.selection_headers,d.selection,[20,17,55],2);sl.getRange(`A5:C${d.selection.length+4}`).format.wrapText=true;
const baseSummaryWidths=[16,31,28,12,13,15,19,14,16,17,14,19,21,20,20,18,18,18,16,19,17,20,22,11,25,17,11,16,18,13,20,20,20,16,16,16,24,13,13];
const summaryWidths=baseSummaryWidths.concat(Array(Math.max(0,d.summary_headers.length-baseSummaryWidths.length)).fill(15)).slice(0,d.summary_headers.length);
const sm=table(isAll?"전체_로트특성":"시범_로트특성",isAll?"Group 1 혼련 전체 로트 특성표":"Group 1 혼련 시범 로트 특성표","집계 키는 성형 Lot No + 혼련 설비입니다. Group 1에서 shape을 추정하지 않습니다.",d.summary_headers,d.summary,summaryWidths,2);if(d.summary.length)sm.getRange(`I5:V${d.summary.length+4}`).setNumberFormat("0.00");
const st=table("수치통계","혼련 수치항목 통계","원본 값을 보존하면서 설비별로 합계·평균·표준편차·최소·중앙값·P95·최대를 계산했습니다.",d.stat_headers,d.stats,[16,31,31,11,14,14,14,14,14,14,14,14,14],2);if(d.stats.length)st.getRange(`E5:M${d.stats.length+4}`).setNumberFormat("0.00");
const detailWidths=[29,20,11,16].concat(Array(d.detail_headers.length-4).fill(16));
const de=table(isAll?"전체_배치상세":"시범_배치상세",isAll?"전체 원본 혼련 기록":"대표 로트 원본 혼련 기록","파일명·시트명·Excel 행과 42개 원본 컬럼을 그대로 보존했습니다.",d.detail_headers,d.details,detailWidths,3);de.getRange(`A4:${col(d.detail_headers.length)}${d.details.length+4}`).format.wrapText=true;
if(d.bridge){const br=table("혼련_로트연결표","혼련 원본 행과 성형 로트 연결표","복수 로트 행은 각 로트에 연결하지만 수량·총중량은 미배분으로 표시합니다.",d.bridge_headers,d.bridge,[29,20,11,27,17,31,20,12,15,20,20],3);if(d.bridge.length)br.getRange(`A5:K${d.bridge.length+4}`).format.wrapText=true;}
if(d.unlinked){const un=table("미연결_혼련기록","미정·공란 혼련 기록","로트 특성 집계에서 제외한 기록을 원본 위치와 함께 보존합니다.",d.unlinked_headers,d.unlinked,[29,20,11,17,28,20,20,20,55],3);if(d.unlinked.length)un.getRange(`A5:I${d.unlinked.length+4}`).format.wrapText=true;}
const lk=table("G1_G2_연결검증","Group 1·2 로트 및 시간 연결","G1 배출시각을 G2 시작 이전·생산 중·종료 이후로 나누어 확인했습니다.",d.link_headers,d.links,[16,31,11,20,11,17,18,11,20,20,17,17,17,25],2);lk.getRange(`A5:N${d.links.length+4}`).format.wrapText=true;
const issue=table("확인필요","시범 로트 확인필요 항목","동일 Pallet No의 서로 다른 작업 기록은 삭제하지 않았습니다.",d.issue_headers,d.issues,[16,31,23,11,75],2);if(d.issues.length)issue.getRange(`A5:E${d.issues.length+4}`).format.wrapText=true;
const rule=table("집계기준","Group 1 혼련 특성 집계 기준","전체 로트 분석에도 동일하게 적용할 규칙입니다.",d.rule_headers,d.rules,[24,100],1);rule.getRange(`B5:B${d.rules.length+4}`).format.wrapText=true;rule.getRange(`A5:B${d.rules.length+4}`).format.autofitRows();

wb.recalculate();
const errs=await wb.inspect({kind:"match",searchTerm:"#REF!|#DIV/0!|#VALUE!|#NAME\\?|#N/A|#NUM!|#NULL!|#SPILL!|#CALC!",options:{useRegex:true,maxResults:100},summary:"formula error scan"});console.log(errs.ndjson);
const output=await SpreadsheetFile.exportXlsx(wb);await output.save(args["--output-xlsx"]);console.log(JSON.stringify({output:args["--output-xlsx"],sheets:(await wb.inspect({kind:"sheet",include:"id,name"})).ndjson}));
