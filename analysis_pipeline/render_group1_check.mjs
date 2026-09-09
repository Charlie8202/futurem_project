import fs from "node:fs/promises";
import path from "node:path";
import { FileBlob, SpreadsheetFile } from "@oai/artifact-tool";

const input=process.argv[2],outDir=process.argv[3];
await fs.mkdir(outDir,{recursive:true});
const wb=await SpreadsheetFile.importXlsx(await FileBlob.load(input));
for(const [name,sheetName,range] of [
 ["검증요약","검증_요약","A1:C11"],
 ["선정로트","선정_로트","A1:C9"],
 ["시범특성_기본","시범_로트특성","A1:V11"],
 ["연결검증","G1_G2_연결검증","A1:N11"],
]){
 const img=await wb.render({sheetName,range,scale:1});
 await fs.writeFile(path.join(outDir,`${name}.png`),new Uint8Array(await img.arrayBuffer()));
 const check=await wb.inspect({kind:"table",range:`${sheetName}!${range}`,include:"values,formulas",tableMaxRows:20,tableMaxCols:25,maxChars:12000});
 console.log(check.ndjson);
}
