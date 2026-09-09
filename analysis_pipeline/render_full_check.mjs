import fs from "node:fs/promises";
import path from "node:path";
import { FileBlob, SpreadsheetFile } from "@oai/artifact-tool";

const input=process.argv[2],outDir=process.argv[3];
await fs.mkdir(outDir,{recursive:true});
const wb=await SpreadsheetFile.importXlsx(await FileBlob.load(input));
for(const [name,sheetName,range] of [
 ["검증요약","검증_요약","A1:C16"],
 ["검증표본","검증_표본","A1:H9"],
 ["전체특성_기본","전체_로트특성","A1:U12"],
 ["전체특성_확장통계","전체_로트특성","AI4:BG12"],
]){
 const img=await wb.render({sheetName,range,scale:1});
 await fs.writeFile(path.join(outDir,`${name}.png`),new Uint8Array(await img.arrayBuffer()));
}
for(const range of ["검증_요약!A1:C16","검증_표본!A1:H9","전체_로트특성!A1:U9","전체_로트특성!AI4:BG9"]){
 const check=await wb.inspect({kind:"table",range,include:"values,formulas",tableMaxRows:20,tableMaxCols:30,maxChars:12000});
 console.log(check.ndjson);
}
