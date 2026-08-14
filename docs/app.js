const FILES = [
  { name: "Invoice_Jan-26.pdf", year: "2026", category: "Finance", month: "January", why: "Jan-26 + invoice" },
  { name: "Contract_Legal_Mar25.docx", year: "2025", category: "Legal", month: "March", why: "Legal + Mar25" },
  { name: "Sales_Orders_Jul25.xlsx", year: "2025", category: "Sales", month: "July", why: "Sales + Jul'25" },
  { name: "Employee_Handbook_HR.pdf", year: "2026", category: "HR", month: "April", why: "HR keyword" },
  { name: "Q1_Dashboard.pptx", year: "2026", category: "Dashboards", month: "March", why: "Dashboard keyword" },
  { name: "Campaign_Brief_Marketing.docx", year: "2026", category: "Marketing", month: "February", why: "Marketing keyword" },
  { name: "Server_Logs_IT.txt", year: "2026", category: "IT", month: "January", why: "IT keyword" },
  { name: "Budget_FY2026.xlsx", year: "2026", category: "Finance", month: "January", why: "Budget + 2026" },
];

const sourceList = document.getElementById("source-list");
const treeList = document.getElementById("tree-list");
const statusEl = document.getElementById("demo-status");
const btnScan = document.getElementById("btn-scan");
const btnPreview = document.getElementById("btn-preview");
const btnMove = document.getElementById("btn-move");
const btnUndo = document.getElementById("btn-undo");

let classified = [];
let moved = false;

function pathFor(file) {
  return `${file.year}/${file.category}/${file.month}/${file.name}`;
}

function renderSource() {
  sourceList.innerHTML = FILES.map((file) => {
    const classifiedFile = classified.find((item) => item.name === file.name);
    const cls = moved ? "moved" : "";
    const badge = classifiedFile && !moved
      ? `<span class="badge">${classifiedFile.why}</span>`
      : "";
    return `<li class="${cls}">${file.name}${badge}</li>`;
  }).join("");
}

function renderTree() {
  if (!classified.length || (!moved && btnPreview.disabled)) {
    treeList.innerHTML = "<li>Nothing here yet.</li>";
    return;
  }

  if (!moved) {
    treeList.innerHTML = classified
      .map((file) => `<li>${pathFor(file)}</li>`)
      .join("");
    return;
  }

  const tree = {};
  for (const file of classified) {
    tree[file.year] ??= {};
    tree[file.year][file.category] ??= {};
    tree[file.year][file.category][file.month] ??= [];
    tree[file.year][file.category][file.month].push(file.name);
  }

  const lines = [];
  for (const year of Object.keys(tree).sort()) {
    lines.push(`<li class="folder">${year}/</li>`);
    for (const category of Object.keys(tree[year]).sort()) {
      lines.push(`<li class="folder">&nbsp;&nbsp;${category}/</li>`);
      for (const month of Object.keys(tree[year][category]).sort()) {
        lines.push(`<li class="folder">&nbsp;&nbsp;&nbsp;&nbsp;${month}/</li>`);
        for (const name of tree[year][category][month]) {
          lines.push(`<li>&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;${name}</li>`);
        }
      }
    }
  }
  treeList.innerHTML = lines.join("");
}

function setStatus(text) {
  statusEl.textContent = text;
}

btnScan.addEventListener("click", () => {
  classified = FILES.map((file) => ({ ...file }));
  moved = false;
  btnPreview.disabled = false;
  btnMove.disabled = true;
  btnUndo.disabled = true;
  renderSource();
  treeList.innerHTML = "<li>Scan complete. Click Preview to see destinations.</li>";
  setStatus("Scanned 8 files offline. Hashes stored locally — nothing uploaded.");
});

btnPreview.addEventListener("click", () => {
  if (!classified.length) return;
  moved = false;
  btnMove.disabled = false;
  renderSource();
  renderTree();
  setStatus("Preview ready. No files have been moved yet.");
});

btnMove.addEventListener("click", () => {
  if (!classified.length) return;
  moved = true;
  btnUndo.disabled = false;
  btnMove.disabled = true;
  renderSource();
  renderTree();
  setStatus("Moved into Year / Category / Month. Duplicates would be auto-renamed.");
});

btnUndo.addEventListener("click", () => {
  moved = false;
  btnMove.disabled = false;
  btnUndo.disabled = true;
  renderSource();
  renderTree();
  setStatus("Undo complete. Every file is back in the source folder.");
});

renderSource();
renderTree();
