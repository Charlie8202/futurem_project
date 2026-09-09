import fs from "node:fs/promises";
import path from "node:path";
import { FileBlob, SpreadsheetFile } from "@oai/artifact-tool";
const input=process.argv[2],outDir=process.argv[3];
await fs.mkdir(outDir,{recursive:true});
const wb=await SpreadsheetFile.importXlsx(await FileBlob.load(input));
for(const [sheetName,range] of [["재현검증","A1:C10"],["시범_요약","A1:AH9"]]){
 const img=await wb.render({sheetName,range,scale:1});
 await fs.writeFile(path.join(outDir,`preview_${sheetName}.png`),new Uint8Array(await img.arrayBuffer()));
}
const check=await wb.inspect({kind:"table",range:"재현검증!A1:C10",include:"values,formulas",tableMaxRows:12,tableMaxCols:5,maxChars:4000});
console.log(check.ndjson);
