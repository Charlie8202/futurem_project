// M-25FR 부피비중 하락 상관분석 보고서 (2026-12-01) — docx-js
const fs = require("fs");
const path = require("path");
const {
  Document, Packer, Paragraph, TextRun, Table, TableRow, TableCell, ImageRun, AlignmentType,
  HeadingLevel, WidthType, BorderStyle, ShadingType, LevelFormat, Header, Footer, PageNumber, PageBreak,
} = require("docx");

const OUT = "C:\\Users\\POSCOFUTUREM\\Documents\\GitHub\\futurem_project\\outputs\\analysis_20261201_bulk_density";
const FIG = path.join(OUT, "fig");
const FONT = "맑은 고딕";
const CONTENT_W = 9026; // A4, 여백 1440 양쪽 → 11906 - 2880

const border = { style: BorderStyle.SINGLE, size: 4, color: "BFBFBF" };
const borders = { top: border, bottom: border, left: border, right: border };

function p(text, opt = {}) {
  const runs = Array.isArray(text) ? text : [new TextRun({ text, font: FONT, size: opt.size || 21, bold: opt.bold, color: opt.color })];
  return new Paragraph({ children: runs, spacing: { after: opt.after ?? 120, line: 300 }, alignment: opt.align, ...(opt.numbering ? { numbering: opt.numbering } : {}) });
}
function r(text, o = {}) { return new TextRun({ text, font: FONT, size: o.size || 21, bold: o.bold, color: o.color, italics: o.italics }); }
function bullet(children, level = 0) {
  return new Paragraph({ children: Array.isArray(children) ? children : [r(children)], numbering: { reference: "bul", level }, spacing: { after: 80, line: 290 } });
}
function h1(t) { return new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun({ text: t, font: FONT })] }); }
function h2(t) { return new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun({ text: t, font: FONT })] }); }

function table(headers, rows, widths, opt = {}) {
  const total = widths.reduce((a, b) => a + b, 0);
  const mk = (txt, w, head, hl) => new TableCell({
    borders, width: { size: w, type: WidthType.DXA },
    shading: head ? { fill: "E8EEF7", type: ShadingType.CLEAR } : (hl ? { fill: "FFF4E5", type: ShadingType.CLEAR } : undefined),
    margins: { top: 60, bottom: 60, left: 100, right: 100 },
    children: [new Paragraph({ alignment: head ? AlignmentType.CENTER : (typeof txt === "string" && /^[-+−]?[0-9][0-9.,]*\s?(%|초|℃|h)?$/.test(txt) ? AlignmentType.RIGHT : AlignmentType.LEFT),
      children: [new TextRun({ text: String(txt), font: FONT, size: 18, bold: head || (opt.boldCells || []).some(([ri, ci]) => ri === -2) })] })],
  });
  return new Table({
    width: { size: total, type: WidthType.DXA }, columnWidths: widths,
    rows: [
      new TableRow({ tableHeader: true, children: headers.map((h, i) => mk(h, widths[i], true)) }),
      ...rows.map((row, ri) => new TableRow({ children: row.map((c, i) => mk(c, widths[i], false, (opt.hlRows || []).includes(ri))) })),
    ],
  });
}

function img(file, wPx, hPx, caption) {
  const data = fs.readFileSync(path.join(FIG, file));
  const w = 600, h = Math.round(w * hPx / wPx);
  return [
    new Paragraph({ alignment: AlignmentType.CENTER, spacing: { before: 120, after: 60 }, children: [new ImageRun({ type: "png", data, transformation: { width: w, height: h }, altText: { title: caption, description: caption, name: file } })] }),
    new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 200 }, children: [r(caption, { size: 18, color: "595959" })] }),
  ];
}

// 그림 크기(픽셀)
const sizeOf = (f) => { const b = fs.readFileSync(path.join(FIG, f)); return [b.readUInt32BE(16), b.readUInt32BE(20)]; };
const [dW, dH] = sizeOf("trend_density.png");
const [sW, sH] = sizeOf("trend_strength.png");
const [bW, bH] = sizeOf("trend_bom.png");

const children = [
  new Paragraph({ alignment: AlignmentType.LEFT, spacing: { after: 80 }, children: [new TextRun({ text: "M-25FR 부피비중 하락 원인 분석", font: FONT, size: 40, bold: true })] }),
  new Paragraph({ spacing: { after: 60 }, children: [r("불소성 MgO-C 벽돌 · B7 공장 · 2025-01 ~ 2026-11 · 로트 단위 상관분석", { size: 22, color: "404040" })] }),
  new Paragraph({ spacing: { after: 240 }, border: { bottom: { style: BorderStyle.SINGLE, size: 6, color: "2A78D6", space: 4 } },
    children: [r("작성 2026-12-01 · 근거 데이터 outputs/run_20261201_172656 (통합 Dataset 7,083 × 256)", { size: 18, color: "7F7F7F" })] }),

  h1("1. 요약"),
  bullet([r("부피비중은 2026년 3분기부터 떨어졌다. ", { bold: true }), r("분기 중앙값 2.966(2026Q1) → 2.935(2026Q4). 2025년에는 오히려 올랐다.")]),
  bullet([r("성형 직후 소지비중은 올랐는데 완제품 부피비중만 떨어졌다. ", { bold: true }), r("두 값의 차이가 0.012 → 0.060 으로 커졌다. 성형 뒤 건조(바인더 경화) 단계 또는 두 값의 측정 방법 · 시점 차이에서 생긴 변화로 보인다.")]),
  bullet([r("같은 시점에 원료 BOM 이 한꺼번에 바뀌었다. ", { bold: true }), r("폐배토(CRECYCLE) 재투입 · CFMG 미분 4~5% → 2.5% · 총혼련시간 1,500 → 970초 · 4분기 재생MgO(CCRM96_5-) 0%. 부피비중과 가장 강하게 함께 움직인 변수는 폐배토 비율(부분상관 −0.40)이다.")]),
  bullet([r("건조로 기록으로는 설명되지 않는다. ", { bold: true }), r("건조시간 24h 고정 · 6존 온도 그대로 · 온도와 부피비중의 관계 |r| ≤ 0.10.")]),
  bullet([r("압축강도는 충진을 따른다. ", { bold: true }), r("상대충진 · Mixer모터전류 · 충진깊이와 +0.41. 부피비중과 따르는 요인이 달라 「부피비중↓ · 압축강도↑」가 함께 나타날 수 있다.")]),
  p([r("※ 관측된 상관이며 원인을 확정한 것이 아니다. 같은 시기에 여러 원료가 함께 바뀌어 하나씩 떼어 볼 수 없다.", { size: 19, color: "7F7F7F", italics: true })], { after: 200 }),

  h1("2. 분석 범위와 방법"),
  table(["항목", "내용"], [
    ["제품 · 공장", "M-25FR(불소성 MgO-C) · B7 — 성형 → 건조로(24h) → 완제품, 소성 공정 없음"],
    ["기간 · 단위", "2025-01-01 ~ 2026-11-17 · 로트+형상 455개(부피비중 측정 있음)"],
    ["변수", "61개 — 성형 · 혼련 · 혼련물 입도 · 원료 BOM 비율 · 원료 물성(추정 연결) · CFMG 실투입 · 건조로 · 제품 화학 · 환경 · 시간"],
    ["방법", "부분상관 — 형상 · 배합 · 바인더유형을 통제(그룹 평균 빼기). 순위상관으로도 방향 확인"],
    ["값의 뜻", "소지비중 = 성형 직후(건조 전) · 부피비중 · 기공률 · 압축강도 = 건조 뒤 완제품 제품검사 값"],
    ["그래프", "대시보드 「품질 Trend」 캡처 — 점 = 로트 1개, 선 = 60일 이동 중앙값, 정규화(0~1) 그림은 지표별 최소~최대를 0~1 로"],
  ], [1800, 7226]),
  p("", { after: 120 }),

  h1("3. 부피비중은 2026년 3분기부터 떨어졌다"),
  ...img("trend_density.png", dW, dH, "그림 1. 부피비중 · 소지비중 추세 (M-25FR · B7 · 2025-01 ~ 2026-11, 정규화 0~1)"),
  p("2026년 7월 무렵부터 부피비중은 내려가고 소지비중은 올라가 두 선이 엇갈린다. 분기 중앙값은 다음과 같다."),
  table(["분기", "소지비중(성형 직후)", "부피비중(완제품)", "차이"], [
    ["2025Q1", "2.961", "2.939", "0.023"],
    ["2025Q4", "2.980", "2.969", "0.013"],
    ["2026Q1", "2.973", "2.966", "0.012"],
    ["2026Q2", "2.967", "2.953", "0.015"],
    ["2026Q3", "2.976", "2.940", "0.039"],
    ["2026Q4", "2.995", "2.935", "0.060"],
  ], [1800, 2600, 2600, 2026], { hlRows: [4, 5] }),
  p("", { after: 60 }),
  p("성형 단계에서는 오히려 더 치밀하게 만들어졌다. 그런데 건조를 거친 완제품의 부피비중이 낮아졌다. 따라서 하락은 성형 뒤에 생긴 변화다."),

  h1("4. 같은 시점에 원료 BOM 이 한꺼번에 바뀌었다"),
  ...img("trend_bom.png", bW, bH, "그림 2. 원료 BOM 투입 비율 추세 (단위 %) — 원료_폐배토_비율 = CRECYCLE · 원료_재생MgO_비율 = CCRM96_5- · 원료_CFMG_미분_비율"),
  table(["분기", "폐배토", "CFMG 미분", "재생MgO", "총혼련시간"], [
    ["2026Q1", "0% (미사용)", "4.3%", "4.2%", "1,500초"],
    ["2026Q2", "0% (5월부터 일부)", "5.1%", "4.3%", "1,440초"],
    ["2026Q3", "4.0%", "2.5%", "3.9%", "988초"],
    ["2026Q4", "4.1%", "2.4%", "0%", "966초"],
  ], [1600, 2100, 1800, 1700, 1826], { hlRows: [2, 3] }),
  p("", { after: 60 }),
  p("폐배토는 2025-10-12 부터 2026-04 까지 쓰지 않다가 2026-05 부터 다시 들어갔고, 2026-08 이후 로트의 84~96% 에 쓰였다."),
  h2("부피비중과 함께 움직인 변수 (부분상관)"),
  table(["변수", "전체 455로트", "배합 13 · 일액형 안", "방향"], [
    ["폐배토 비율", "−0.40", "−0.50", "많을수록 부피비중 낮음"],
    ["흑연 비율", "+0.26", "+0.51", "많을수록 높음"],
    ["CFMG 미분 비율", "+0.25", "+0.49", "많을수록 높음"],
    ["재생MgO 비율", "+0.23", "—", "많을수록 높음"],
    ["총혼련시간", "+0.21", "+0.38", "길수록 높음"],
  ], [2400, 1800, 2200, 2626]),
  p("", { after: 60 }),
  p("소지비중 − 부피비중 차이와의 관계도 같은 방향이다. CFMG 미분이 적을수록(−0.42), 폐배토가 많을수록(+0.28) 차이가 커졌다."),
  h2("BOM 조합별 비교"),
  table(["폐배토 · CFMG 미분 · 재생MgO", "로트", "부피비중", "소지비중−부피비중"], [
    ["없음 · 높음 · 있음", "122", "2.963", "0.009"],
    ["있음 · 높음 · 있음", "78", "2.955", "0.006"],
    ["있음 · 낮음 · 없음", "100", "2.939", "0.035"],
    ["있음 · 낮음 · 있음", "32", "2.938", "0.052"],
  ], [3800, 1200, 1800, 2226], { hlRows: [2, 3] }),
  p("", { after: 60 }),
  p([r("CFMG 미분 「높음」 = 3.5% 초과. 표의 위 두 줄처럼 폐배토가 있어도 CFMG 미분이 높으면 부피비중이 유지된다. 아래 두 줄처럼 CFMG 미분이 낮은 조합에서 부피비중이 낮고 차이가 크다. ", {}), r("폐배토 하나보다 CFMG 미분 축소와 함께 움직인다.", { bold: true })]),
  p([r("한계: 같은 분기 안에서 폐배토를 쓴 로트와 안 쓴 로트의 부피비중 차이는 작다(2026Q3 2.935 대 2.942). 여러 원료가 같은 시기에 함께 바뀌어 무엇이 원인인지 이 데이터로 가를 수 없다.", { size: 19, color: "7F7F7F" })]),

  h1("5. 건조로 기록으로는 설명되지 않는다"),
  table(["분기", "건조시간", "건조로 피크", "6존 전체 평균"], [
    ["2026Q1", "24 h", "174.1 ℃", "147.3 ℃"],
    ["2026Q2", "24 h", "173.0 ℃", "147.2 ℃"],
    ["2026Q3", "24 h", "171.9 ℃", "147.0 ℃"],
    ["2026Q4", "24 h", "172.2 ℃", "145.5 ℃"],
  ], [1800, 2000, 2600, 2626]),
  p("", { after: 60 }),
  p("건조시간은 394개 로트 모두 24시간이다. 6개 존의 온도는 하락이 시작된 2026Q3 전후로 거의 그대로다. 존별 온도와 부피비중, 소지비중 − 부피비중 차이의 부분상관은 모두 |r| 0.10 이하였다."),

  h1("6. 압축강도 · 기공률은 충진을 따른다"),
  ...img("trend_strength.png", sW, sH, "그림 3. 압축강도 · 부피비중 · 기공률 추세 (정규화 0~1)"),
  table(["대상", "함께 움직인 변수 (부분상관)"], [
    ["압축강도", "상대충진 +0.41 · Mixer모터전류 +0.41 · 충진깊이 +0.41 · 바인더온도 +0.39 · 혼련입도 0.300mm 이하 +0.35"],
    ["기공률", "Mixer모터전류 −0.52 · 상대충진 −0.46 · 충진깊이 −0.45 · 혼련입도 0.075mm 이하 +0.39"],
  ], [1600, 7426]),
  p("", { after: 60 }),
  bullet("혼련 → 충진 → 압축강도 · 기공률로 이어지는 흐름(2026-11-09 분석)이 2025~2026년에도 그대로 나타난다."),
  bullet("2026년 4~9월 압축강도 상승의 큰 몫은 배합 구성이다. 기공률이 낮고 압축강도가 높은 배합 13A(중앙 411) · 2B1(426)이 많아졌다. 같은 배합 13 만 보면 11월 압축강도는 357 로 오히려 낮다."),
  bullet("부피비중은 원료 BOM 을, 압축강도는 충진을 따른다. 따르는 요인이 달라 두 지표가 반대로 움직일 수 있다."),
  bullet("원료 SiO2 · CaO 가중값도 압축강도와 ±0.42 로 나왔지만, 입고 시기로 추정해 붙인 값이라 시기 흐름과 섞여 있다(시간과 −0.43 · +0.64). 원인 후보로 보기 어렵다."),

  h1("7. 이액형 바인더"),
  table(["바인더 (2026 중앙값)", "부피비중", "기공률", "압축강도"], [
    ["이액형", "2.910", "3.23", "367"],
    ["일액형", "2.950", "2.32", "399"],
  ], [2600, 2100, 2100, 2226]),
  p("", { after: 60 }),
  p("이액형이 부피비중 · 압축강도가 낮은 것은 맞다. 다만 이액형 비율은 달마다 0~36% 로 오르내려 2026년 3분기부터의 꾸준한 하락과 시점이 맞지 않는다. 분석에서는 통제 변수로 넣었다."),

  h1("8. 확인이 필요한 사항"),
  new Paragraph({ numbering: { reference: "num", level: 0 }, spacing: { after: 80, line: 290 }, children: [r("2026년 5~8월의 BOM 변경(폐배토 재투입 · CFMG 미분 축소 · 혼련시간 단축)과 4분기 재생MgO(CCRM96_5-) 중단이 의도된 배합 변경이었는가.")] }),
  new Paragraph({ numbering: { reference: "num", level: 0 }, spacing: { after: 80, line: 290 }, children: [r("같은 시기에 바인더 제품 · 투입 조건이 바뀌었는가 — 건조 중 바인더 경화가 성형 뒤 변화의 후보다.")] }),
  new Paragraph({ numbering: { reference: "num", level: 0 }, spacing: { after: 200, line: 290 }, children: [r("소지비중(성형검사) · 부피비중(제품검사)의 측정 방법이나 시점이 2026년 중반에 바뀌었는가.")] }),

  h1("부록. 분석 자료"),
  bullet("분석 결과 표: outputs/analysis_20261201_bulk_density/부피비중_상관분석_M-25FR_B7_2025-2026.xlsx (대상별 상관 · 변수 시간추세 · 배합13 일액형 · 월별 중앙값)"),
  bullet("월별 중앙값 · BOM 조합 비교: monthly.csv · bom_combo.csv · 분석 스크립트 bulk_corr.py"),
  bullet("작업 기록: LOG.MD 68절 · 원본 값은 바꾸지 않았다(읽기 전용)"),
];

const doc = new Document({
  creator: "MgO-C 품질분석", title: "M-25FR 부피비중 하락 원인 분석",
  styles: {
    default: { document: { run: { font: FONT, size: 21 } } },
    paragraphStyles: [
      { id: "Heading1", name: "Heading 1", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { font: FONT, size: 28, bold: true, color: "1F3864" }, paragraph: { spacing: { before: 300, after: 140 }, keepNext: true, outlineLevel: 0 } },
      { id: "Heading2", name: "Heading 2", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { font: FONT, size: 23, bold: true, color: "2F5496" }, paragraph: { spacing: { before: 200, after: 100 }, keepNext: true, outlineLevel: 1 } },
    ],
  },
  numbering: { config: [
    { reference: "bul", levels: [{ level: 0, format: LevelFormat.BULLET, text: "•", alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 540, hanging: 270 } } } }] },
    { reference: "num", levels: [{ level: 0, format: LevelFormat.DECIMAL, text: "%1.", alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 540, hanging: 360 } } } }] },
  ] },
  sections: [{
    properties: { page: { size: { width: 11906, height: 16838 }, margin: { top: 1300, right: 1440, bottom: 1300, left: 1440 } } },
    headers: { default: new Header({ children: [new Paragraph({ alignment: AlignmentType.RIGHT, children: [r("M-25FR 부피비중 하락 원인 분석 · 2026-12-01", { size: 16, color: "8C8C8C" })] })] }) },
    footers: { default: new Footer({ children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ children: [PageNumber.CURRENT], font: FONT, size: 16, color: "8C8C8C" })] })] }) },
    children,
  }],
});

Packer.toBuffer(doc).then((buf) => {
  const f = path.join(OUT, "M-25FR_부피비중_하락_상관분석_보고서.docx");
  fs.writeFileSync(f, buf);
  console.log("written", f, buf.length);
});
