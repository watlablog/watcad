"use strict";

const shapes = [
  "Interlocking Parts", "Geometric Cube", "Boolean Geometry",
  "WAT Cube", "WAT Inlay", "WAT Block",
  "WAT Cut", "WAT Union", "WAT Overlap",
  "Inlay · Cut", "Inlay · Frame", "Inlay · Duo",
  "Duo · Bold", "Duo · Point", "Duo · CAD"
];
const palettes = [
  ["Graphite & Teal", "#253442", "#20C5B5"],
  ["Navy & Cyan", "#19324D", "#38BDF8"],
  ["Charcoal & Orange", "#292D32", "#FF783E"],
  ["Indigo & Violet", "#4338CA", "#A78BFA"],
];
const types = ["Bold", "Machined", "Wide"];
const $ = id => document.getElementById(id);

// E1–E3 share the upper A. Project two 100-unit faces, separated by six units
// at the centre seam, so that the W/C and T/D outlines never meet.
function framed(ink, letters, engraved) {
  const left = engraved
    ? "M0 0H100V38H85V15H66V63H59V15H41V63H34V15H15V85H42L50 76L58 85H85V62H100V100H0Z"
    : "M0 0H100V22H86V14H14V86H86V78H100V100H0Z";
  const right = engraved
    ? "M0 0H84L100 16V84L84 100H0ZM15 15H84V37H60V85H39V37H15Z"
    : "M0 0H82L100 18V82L82 100H0ZM14 14V86H76L86 76V24L76 14Z";
  const w = "M23 23H38V61H46V23H61V61H69V23H84V77H61L54 69 46 77H23Z";
  const t = "M24 24H76V40H58V76H42V40H24Z";
  function side(matrix, outline, glyph) {
    return `<g transform="matrix(${matrix})"><path fill="${ink}" fill-rule="evenodd" d="${outline}"/>
      ${engraved ? "" : `<path fill="${letters}" d="${glyph}"/>`}</g>`;
  }
  return side(".52 .30 0 .55 9 40", left, w) + side(".52 -.30 0 .55 67 70", right, t);
}

function refined(ink, accent, pointed, darkCenter = false) {
  const a = pointed
    ? "M26 33 64 11 102 33 92 39 84 34.5H44L36 39Z"
    : "M25 33 64 10.5 103 33 91 40 83 35.5H45L37 40Z";
  const counter = pointed ? "M47 30H81L64 20Z" : "M49 30H79L64 21Z";
  const w = pointed
    ? "M24 26H36L42 53L49 26H58L65 53L71 26H83L65 78 53.5 47 42 78Z"
    : "M23 26H36L42 53L49 26H59L66 53L72 26H85L70 75H64L54 47L44 75H38Z";
  return `<path fill="${accent}" fill-rule="evenodd" d="M9 33 64 2 119 33 64 64Z ${a}"/>
    <path fill="${darkCenter ? ink : accent}" d="${counter}"/>
    <g transform="matrix(.52 .30 0 .55 9 40)">
      <path fill="${ink}" d="M0 0H100V23H88V17H17V83H88V77H100V100H0Z"/>
      <path fill="${accent}" d="${w}"/>
    </g>
    <g transform="matrix(.52 -.30 0 .55 67 70)">
      <path fill="${ink}" fill-rule="evenodd" d="M0 0H80L100 20V80L80 100H0ZM17 17V83H73L83 73V27L73 17Z"/>
      <path fill="${accent}" d="M26 26H74V38H57V75H43V38H26Z"/>
    </g>`;
}

// Each symbol occupies the same 128-unit square. The gaps and holes are transparent.
function mark(shape, [, ink, accent], size = "100%") {
  const topA = `<path fill="${accent}" fill-rule="evenodd" d="M9 33 64 2 119 33 64 64ZM24 33 64 10 104 33 91 40.5 83 36H45L37 40.5ZM55 30H73L64 24Z"/>`;
  const plate = `<path fill-rule="evenodd" d="M32 9H96C109.25 9 120 19.75 120 33
    C120 41.84 112.84 49 104 49H81Q75 49 71 53L57 67Q53 71 47 71H24
    C15.16 71 8 63.84 8 55V33C8 19.75 18.75 9 32 9Z
    M21 29a7 7 0 1 0 14 0a7 7 0 1 0 -14 0
    M93 29a7 7 0 1 0 14 0a7 7 0 1 0 -14 0"/>`;
  const cutW = `M9 40 61 70V125L9 95ZM16 53 25 58.2V84L30 86.9V61.1L40 66.9V92.7L45 95.6V69.8L54 75V111L39 102 35 94 31 98 16 89Z`;
  const drawings = [
    `<g fill="${ink}">${plate}</g>
     <g fill="${accent}" transform="rotate(180 64 64)">${plate}</g>`,
    `<path fill="${accent}" d="M64 3 117 33.6 64 64.2 11 33.6Z
        M64 27 52.6 33.6 64 40.2 75.4 33.6Z" fill-rule="evenodd"/>
     <path fill="${ink}" d="M11 42.4 60 70.7V125L11 96.7Z
        M68 70.7 117 42.4V96.7L68 125V100.8L96 84.6V72.7L68 88.9Z"/>`,
    `<path fill="${ink}" d="M27 9H81V34A47 47 0 0 0 34 81H9V27A18 18 0 0 1 27 9Z"/>
     <path fill="${accent}" d="M89 42.83A39 39 0 1 1 42.83 89H71A18 18 0 0 0 89 71Z"/>
     <path fill="${ink}" d="M42 81A39 39 0 0 1 81 42V69A12 12 0 0 1 69 81Z"/>`,
    // W on the left, A as the upper face, T on the right.
    `<path fill="${ink}" d="M9 40 23 48V84L29 87.5V51.5L41 58.5V94.5L47 98V62L61 70V125L40 113 35 104 30 107 9 95Z"/>
     <path fill="${accent}" fill-rule="evenodd" d="M9 33 64 2 119 33 88 51 77 44.5H51L40 51Z M46 31H82L64 20Z"/>
     <path fill="${ink}" d="M67 70L119 40V59L105 67V103L81 117V81L67 89Z"/>`,
    // Two arrangements cut out of a solid cube.
    `<path fill="${ink}" fill-rule="evenodd" d="${cutW}
        M67 70L119 40V95L67 125ZM75 74V84L86 77.65V106L99 98.5V70.1L111 63.2V53.2Z"/>
     ${topA}`,
    `<path fill="${ink}" fill-rule="evenodd" d="${cutW}
        M67 70L119 40V95L67 125ZM73 111L84 69 102 58 113 89 101 96 99 89 87 96 85 104ZM89 86 97 81 93 72Z"/>
     <path fill="${accent}" fill-rule="evenodd" d="M9 33 64 2 119 33 64 64ZM29 33 64 13 99 33 88 39.5 72 30 72 49 64 53.5 56 49 56 30 40 39.5Z"/>`,
    // Subtract three letters from a plate with a semicircular end.
    `<path fill="${ink}" fill-rule="evenodd" d="M4 39Q4 23 20 23H62L43 105H20Q4 105 4 89Z
        M10 43H18L23 68 28 43H35L39 68 44 43H52L43 85H36L31 63 26 85H19Z
        M66 47 59 73H73ZM56 82H76L81 105H51Z"/>
     <path fill="${accent}" fill-rule="evenodd" d="M70 23H83A41 41 0 0 1 89 104.56Z
        M83 43H113V52H102V85H94V52H83Z"/>`,
    // The centre stroke of W is also A. The lower bar closes the shape with T.
    `<path fill="${ink}" fill-rule="evenodd" d="M5 12H26L37 51 54 12H74L91 51 102 12H123L103 80H83L75 62H53L45 80H25ZM64 31 57 48H71Z"/>
     <path fill="${accent}" d="M25 86H103V102H74V122H54V102H25Z"/>`,
    // The A sits on the intersection of the square and the circle.
    `<path fill="${ink}" fill-rule="evenodd" d="M24 5H83V36A47 47 0 0 0 36 83H5V24A19 19 0 0 1 24 5Z
        M13 15H23L27 34 32 15H40L45 34 49 15H59L50 46H40L36 30 32 46H22Z"/>
     <path fill="${accent}" fill-rule="evenodd" d="M89 42.44A41 41 0 1 1 42.44 89H89Z M70 94H109V102H94V115H85V102H70Z"/>
     <path fill="${ink}" fill-rule="evenodd" d="M44 83 59 50H71L84 83H73L71 77H57L55 83ZM60 70H69L64.5 59Z"/>`,
    topA + framed(ink, ink, true),
    topA + framed(ink, ink, false),
    topA + framed(ink, accent, false),
    refined(ink, accent, false),
    refined(ink, accent, true),
    refined(ink, accent, false, true)
  ];
  return `<svg aria-hidden="true" width="${size}" viewBox="0 0 128 128">${drawings[shape]}</svg>`;
}

// Original letter outlines in cap-height units. The A is repeated at both bearings.
const lettering = [
  {
    width: 635, positions: [0, 129, 226, 325, 424, 542],
    W: "M0 0H27L42 63 59 0H79L96 63 111 0H138L109 100H84L69 46 54 100H29Z",
    A: "M0 100 40 0H69L109 100H81L74 81H35L28 100ZM43 60H66L54.5 29Z",
    T: "M0 0H91V23H59V100H32V23H0Z",
    C: "M96 22 76 37Q67 22 52 22C18 22 18 78 52 78Q67 78 76 63L96 78Q80 102 51 102C-17 102 -17 -2 51 -2Q80 -2 96 22Z",
    D: "M0 0H41C111 0 111 100 41 100H0ZM26 23V77H40C74 77 74 23 40 23Z"
  },
  {
    width: 683, positions: [0, 146, 248, 354, 467, 589],
    W: "M0 0H24L37 75H42L60 0H82L100 75H105L118 0H142L121 100H85L71 39 57 100H21Z",
    A: "M0 100 36 0H72L108 100H82L76 81H32L26 100ZM39 60H69L57 23H51Z",
    T: "M0 0H92V22H58V100H34V22H0Z",
    C: "M21 0H74L94 20V36H70V29L63 22H31L24 29V71L31 78H63L70 71V64H94V80L74 100H21L0 79V21Z",
    D: "M0 0H70L94 24V76L70 100H0ZM24 22V78H60L70 68V32L60 22Z"
  },
  {
    width: 771, positions: [0, 174, 291, 414, 531, 664],
    W: "M0 0H20L44 80 72 0H90L118 80 142 0H162L129 100H108L81 24 54 100H33Z",
    A: "M0 100 51 0H73L124 100H103L92 77H32L21 100ZM40 61H84L62 16Z",
    T: "M0 0H106V17H62.5V100H43.5V17H0Z",
    C: "M107 24 90 33Q79 15 55 15C7 15 7 85 55 85Q79 85 90 67L107 76Q92 102 55 102C-18 102 -18 -2 55 -2Q92 -2 107 24Z",
    D: "M0 0H51C125 0 125 100 51 100H0ZM19 17V83H51C99 83 99 17 51 17Z"
  }
];

function word(type, [, ink, accent], offset) {
  const face = lettering[type];
  const glyphs = [..."WATCAD"].map((letter, i) =>
    `<path transform="translate(${face.positions[i]} 0)" d="${face[letter]}"/>`).join("");
  return `<svg role="img" aria-label="WATCAD" width="100%" viewBox="0 -2 ${face.width + offset} ${104 + offset * .75}" fill-rule="evenodd">
    <g fill="${accent}" transform="translate(${offset} ${offset * .75})">${glyphs}</g>
    <g fill="${ink}">${glyphs}</g>
  </svg>`;
}

// Neutral neighbouring app symbols give the central mark a consistent scale on both backgrounds.
const neighbors = [
  '<rect width="48" height="48" rx="11" fill="#2886ea"/><path d="M7 13H41V35H7Z" fill="white"/><path d="M6 13 24 27 42 13" fill="none" stroke="#2886ea" stroke-width="2"/>',
  '<rect width="48" height="48" rx="11" fill="#242733"/><path d="M10 14 20 23 10 32M23 33H36" fill="none" stroke="white" stroke-width="3"/>',
  '<rect width="48" height="48" rx="11" fill="#fff"/><path d="M0 14V11Q0 0 11 0H37Q48 0 48 11V14Z" fill="#f66050"/><path fill="#2b3740" d="M11 20H17V26H11ZM21 20H27V26H21ZM31 20H37V26H31ZM11 30H17V36H11ZM21 30H27V36H21Z"/>',
  '<rect width="48" height="48" rx="11" fill="#48b674"/><path d="M10 35V25H16V35ZM21 35V18H27V35ZM32 35V10H38V35Z" fill="white"/>'
].map(icon => `<svg aria-hidden="true" viewBox="0 0 48 48">${icon}</svg>`);

const groups = [
  ["shapes", "形", shapes], ["palettes", "色", palettes.map(p => p[0])], ["types", "書体", types]
];
const code = i => ["A", "B", "C", "D", "E", "F", "G", "H", "I", "E1", "E2", "E3", "E4", "E5", "E4+"][i];
const initial = { shapes: 14, palettes: 0, types: 0 };
for (const [id, label, names] of groups) {
  $(id).innerHTML = names.map((name, i) =>
    `<label><input type="radio" name="${id}" value="${i}" ${i === initial[id] ? "checked" : ""}>
       <span class="art"></span><span class="name"><span class="code">${code(i)}</span>${name}</span>
     </label>`).join("");
  const select = document.createElement("select");
  const control = document.createElement("label");
  control.append(label, select);
  select.id = id + "Choice";
  names.forEach((name, i) => select.add(new Option(`${code(i)} · ${name}`, i)));
  document.querySelector(".selects").append(control);
  select.onchange = () => {
    $(id).querySelectorAll("input")[select.selectedIndex].checked = true;
    render();
  };
}

$("shapes").children[initial.shapes].id = "inlay";
const ranges = [...document.querySelectorAll("input[type=range]")];
function render() {
  const [shape, color, type] = groups.map(([id]) => {
    const i = Number($(id).querySelector(":checked").value);
    $(id + "Choice").selectedIndex = i;
    return i;
  });
  const palette = palettes[color];
  const [offset, alpha, width] = ranges.map(input => {
    input.previousElementSibling.value = input.value + "%";
    return input.valueAsNumber;
  });
  const symbol = mark(shape, palette);
  const logo = word(type, palette, offset);
  $("shapes").querySelectorAll(".art").forEach((el, i) => el.innerHTML = mark(i, palette));
  $("palettes").querySelectorAll(".art").forEach((el, i) => {
    const swatches = palettes[i].slice(1).map(hex => `<span><i style="background:${hex}"></i>${hex}</span>`);
    el.innerHTML = mark(shape, palettes[i]) + `<span class="hex">${swatches.join("")}</span>`;
  });
  $("types").querySelectorAll(".art").forEach((el, i) => el.innerHTML = word(i, palette, offset));
  $("watermark").innerHTML = logo;
  $("watermark").style.opacity = alpha / 100;
  $("watermark").style.width = width * 1121 / 1160 + "%";
  $("lockup").innerHTML = symbol + logo;
  document.querySelector(".docks").innerHTML = ["light", "dark"].map(mode =>
    `<div class="dock ${mode}"><div class="tray">${neighbors[0]}${neighbors[1]}
       <div class="running">${symbol}</div>${neighbors[2]}${neighbors[3]}</div></div>`).join("");
  document.querySelector(".sizes").innerHTML = [16, 32, 48, 64].map(px =>
    `<figure>${mark(shape, palette, px)}<figcaption>${px}px</figcaption></figure>`).join("");
  $("selection").textContent = `形 ${code(shape)} · 色 ${code(color)} · 書体 ${code(type)} · ずれ ${offset}% · 不透明度 ${alpha}% · 幅 ${width}%`;
  $("status").textContent = "";
}

document.querySelectorAll("input").forEach(control => control.addEventListener("input", render));
$("copy").onclick = async () => {
  try {
    await navigator.clipboard.writeText($("selection").textContent);
    $("status").textContent = "コピーしました";
  } catch {
    const selection = window.getSelection();
    selection.selectAllChildren($("selection"));
    $("status").textContent = "選択した内容を ⌘C または Ctrl+C でコピーできます";
  }
};
$("reset").onclick = () => {
  groups.forEach(([id]) => $(id).querySelectorAll("input")[initial[id]].checked = true);
  ranges.forEach(input => input.value = input.defaultValue);
  render();
};
render();
