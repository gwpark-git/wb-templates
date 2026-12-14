// Show saved observations. No project data or code is fetched. MIT license.
(() => {
  "use strict";
  const get = id => document.getElementById(id);
  const show = (id, value) => { get(id).textContent = value; };
  const observations = JSON.parse(get("observations").textContent);
  // A local file URL can have a separate origin. Build the download from the same cases.
  const link = document.querySelector("a[download]");
  link.addEventListener("click", () => {
    const data = new Blob([JSON.stringify(observations, null, 2) + "\n"], {type: "application/json"});
    link.href = URL.createObjectURL(data);
  }, {once: true});
  const boxes = Array.from(get("loss-panel").querySelectorAll('input[type="checkbox"]'));
  const questions = {repeat: "conversion check", release: "date reuse",
    "intake-step": "intake key", "review-step": "review key"};
  const labels = keys => keys.map(k => questions[k]).join(", ") || "none";
  function display() {
    const mask = boxes.reduce((m, b) => b.checked ? m | (1 << observations.switches.indexOf(b.value)) : m, 0);
    const state = observations.cases[mask];
    const missing = new Set(state.missing);
    const routes = ["No route remains.", state.routes[0] === "manual" ?
      "Only the hand count remains." : "Only the parser log remains.", "Both routes remain."];
    let detail = routes[state.routes.length];
    if (missing.has("raw")) detail += " Both checks need the original input.";
    if (missing.has("terms")) detail += " The permitted columns are unknown.";
    if (state.complete) detail += " A colleague must still perform the check.";
    show("answer", state.complete ? "Ready for review" : "Evidence incomplete");
    show("reason", detail);
    get("answer").classList.toggle("warning", !state.complete);
    show("reuse", state.reuse === "conflict" ? "Still disputed" : state.reuse);
    show("objection", state.withdrawn ? "The objection record is gone. No one has settled the date order." :
      "The editor still needs the second register’s date convention.");
    show("counts", state.reached.length + " of 4 questions reached · " + state.changed.length +
      (state.changed.length === 1 ? " status label changed" : " status labels changed"));
    show("names", "Reached — " + labels(state.reached) + ". Changed — " + labels(state.changed) + ".");
  }
  boxes.forEach(b => b.addEventListener("change", display));
  get("reset").addEventListener("click", () => {
    boxes.forEach(b => { b.checked = false; });
    display();
  });

  function sizes() {
    const n = get("items").valueAsNumber, m = get("failures").valueAsNumber;
    const fmt = n => n.toLocaleString("en-US");
    show("item-label", n);
    show("loss-label", m);
    show("pairs", n + " × " + (n - 1) + " = " + fmt(n * (n - 1)) + " possible directed pairs.");
    show("subsets", fmt(2 ** m) + " combinations including the intact case. Testing one loss at a time takes " +
      fmt(m) + (m === 1 ? " trial." : " trials."));
  }
  ["items", "failures"].forEach(id => get(id).addEventListener("input", sizes));

  function solve() {
    const goal = Number(get("goals").querySelector(":checked").value);
    const {rows, winners} = observations.policies;
    const names = ["Neither", "Hand count", "Parser log", "Both"];
    const body = get("policies");
    body.replaceChildren();
    rows.forEach((row, i) => {
      const best = winners[goal].some(list => list.join() === row.keep.join());
      const tr = document.createElement("tr");
      const cells = [names[i], row.cost, best ? "Minimum" : row.passes[goal] ? "Works" : "Falls short"];
      cells.forEach((value, k) => {
        const cell = document.createElement(k === 0 ? "th" : "td");
        if (k === 0) cell.scope = "row";
        cell.textContent = value;
        tr.appendChild(cell);
      });
      if (best) tr.classList.add("preferred");
      body.appendChild(tr);
    });
    show("best", [
      "Keep one. Either record is sufficient, so the two choices tie.",
      "Keep both. Each can stand in for the other if just one is lost.",
      "No feasible choice. Both checks depend on the same column rule."
    ][goal]);
  }
  get("goals").addEventListener("change", solve);
  display();
  sizes();
  solve();
  ["loss-panel", "scale-panel", "choice-panel"].forEach(id => { get(id).hidden = false; });
})();
