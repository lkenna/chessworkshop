const byId = id => document.getElementById(id);
const symbols = {K:"♔", Q:"♕", R:"♖", B:"♗", N:"♘", P:"♙", k:"♚", q:"♛", r:"♜", b:"♝", n:"♞", p:"♟"};
const names = {k:"king", q:"queen", r:"rook", b:"bishop", n:"knight", p:"pawn"};
const files = "abcdefgh";
let state;
let selected = null;
let flipped = false;
let busy = false;
let requestNumber = 0;

function label(index) {
  return files[index % 8] + (1 + Math.floor(index / 8));
}

function sameSide(piece) {
  return piece !== "." && (piece === piece.toUpperCase()) === state.white;
}

function message(text) {
  byId("message").textContent = text;
}

async function snapshot(index) {
  const token = ++requestNumber;
  const path = index === undefined ? "/position" : "/position?index=" + index;
  const response = await fetch(path);
  const next = await response.json();
  if (token !== requestNumber) return;
  if (!response.ok) throw new Error(next.error || "Could not load the board");
  install(next);
}

function install(next) {
  state = next;
  selected = null;
  byId("promotions").hidden = true;
  byId("inspect").textContent = "Select a square on the live board.";
  render();
}

async function order(action, fields = {}) {
  if (busy) return;
  busy = true;
  try {
    const response = await fetch("/order", {
      method:"POST",
      headers:{"Content-Type":"application/json"},
      body:JSON.stringify({action, revision:state.revision, ...fields})
    });
    const next = await response.json();
    if (response.status === 409) await snapshot();
    if (!response.ok) throw new Error(next.error || "Order failed");
    ++requestNumber;
    install(next);
    message(next.notice || "");
  } catch (error) {
    message(error.message);
  } finally {
    busy = false;
  }
}

function button(text, action) {
  const element = document.createElement("button");
  element.type = "button";
  element.textContent = text;
  element.onclick = action;
  return element;
}

function selectMove(moves) {
  if (moves.length === 1) {
    order("play", {move:moves[0].code});
    return;
  }
  byId("promotions").hidden = false;
  const panel = byId("promotionChoices");
  panel.replaceChildren();
  for (const move of moves) {
    panel.append(button(names[move.promotion], () => order("play", {move:move.code})));
  }
}

async function clickSquare(index) {
  if (busy || state.cursor !== state.total || state.result) return;
  const target = label(index);
  const moves = state.moves.filter(m => m.start === selected && m.end === target);
  if (moves.length) {
    selectMove(moves);
    return;
  }
  selected = sameSide(state.board[index]) && target !== selected ? target : null;
  byId("promotions").hidden = true;
  renderBoard();
  const token = ++requestNumber;
  try {
    const response = await fetch("/inspect?square=" + target);
    const lines = await response.json();
    if (token === requestNumber) byId("inspect").textContent = lines.join("\n");
  } catch (error) {
    message(error.message);
  }
}

function renderBoard() {
  const board = byId("board");
  board.replaceChildren();
  const options = state.moves.filter(m => m.start === selected);
  const targets = new Set(options.map(m => m.end));
  byId("selection").textContent = selected ? selected + " • " + targets.size + " destinations" : "";
  for (let row = 0; row < 8; row++) {
    for (let col = 0; col < 8; col++) {
      const y = flipped ? row : 7 - row;
      const x = flipped ? 7 - col : col;
      const i = y * 8 + x;
      const piece = state.board[i];
      const name = label(i);
      const cell = button(symbols[piece] || "", () => clickSquare(i));
      const description = piece === "." ? "empty" :
        (piece === piece.toUpperCase() ? "White " : "Black ") + names[piece.toLowerCase()];
      cell.className = "square " + ((x+y)%2 ? "light" : "dark");
      cell.classList.toggle("occupied", piece !== ".");
      cell.classList.toggle("selected", name === selected);
      cell.classList.toggle("possible", targets.has(name));
      cell.setAttribute("aria-label", name + " " + description);
      const coord = document.createElement("span");
      coord.className = "coord";
      coord.textContent = name;
      cell.append(coord);
      board.append(cell);
    }
  }
}

function render() {
  renderBoard();
  const historical = state.cursor !== state.total;
  const side = state.white ? "White" : "Black";
  byId("turn").textContent = historical ? "Reviewing half-move " + state.cursor :
    state.result ? state.result.reason + " • " + state.result.score :
    side + " to move" + (state.check ? " • check" : "");
  const list = byId("history");
  list.replaceChildren();
  for (let i = 0; i < state.history.length; i++) {
    const item = button(state.history[i].san, () => visit(i+1));
    item.classList.toggle("current", state.cursor === i+1);
    list.append(item);
  }
  byId("first").disabled = byId("previous").disabled = state.cursor === 0;
  byId("next").disabled = byId("live").disabled = !historical;
  byId("undo").disabled = historical || state.total === 0;
  byId("bot").disabled = byId("finish").disabled = historical || !!state.result;
  byId("claim").hidden = historical || state.claims.length === 0;
}

function visit(index) {
  if (!busy) snapshot(index).catch(error => message(error.message));
}

byId("flip").onclick = () => { flipped = !flipped; renderBoard(); };
byId("first").onclick = () => visit(0);
byId("previous").onclick = () => visit(state.cursor-1);
byId("next").onclick = () => visit(state.cursor+1);
byId("live").onclick = () => visit();
byId("bot").onclick = () => order("bot", {style:byId("style").value});
byId("finish").onclick = () => order("finish", {style:byId("style").value});
byId("undo").onclick = () => order("undo");
byId("claim").onclick = () => order("claim");
byId("new").onclick = () => order("new", {fen:byId("fen").value.trim()});
byId("import").onclick = () => order("import", {pgn:byId("pgn").value});
byId("export").onclick = async () => {
  try {
    byId("pgn").value = await (await fetch("/notation")).text();
  } catch (error) { message(error.message); }
};
visit();
