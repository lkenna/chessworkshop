const byId = id => document.getElementById(id);
const symbols = {K:"♔", Q:"♕", R:"♖", B:"♗", N:"♘", P:"♙", k:"♚", q:"♛", r:"♜", b:"♝", n:"♞", p:"♟"};
const names = {k:"king", q:"queen", r:"rook", b:"bishop", n:"knight", p:"pawn"};
const files = "abcdefgh";
let state;
let selected = null;
let flipped = false;
let busy = false;
let playback = null;

function stopPlayback() {
  playback = null;
  byId("finish").textContent = "Simulate game";
}

async function togglePlayback() {
  if (playback) {
    stopPlayback();
    return;
  }
  if (busy || state.result || state.cursor !== state.total) return;
  const run = {};
  playback = run;
  byId("finish").textContent = "Pause simulation";
  for (let ply = 0; ply < 200 && playback === run && !state.result; ply++) {
    const action = state.claims.length ? "claim" : "bot";
    if (!await order(action, {style:byId("style").value}, true)) break;
    if (!state.result) await new Promise(resolve => setTimeout(resolve, 800));
  }
  if (playback === run) stopPlayback();
}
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

async function order(action, fields = {}, fromPlayback = false) {
  if (!fromPlayback) stopPlayback();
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
    return true;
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

function playMove(move) {
  const reply = byId("reply").checked ? byId("style").value : null;
  order("play", {move:move.code, reply});
}

function selectMove(moves) {
  if (moves.length === 1) {
    playMove(moves[0]);
    return;
  }
  byId("promotions").hidden = false;
  const panel = byId("promotionChoices");
  panel.replaceChildren();
  for (const move of moves) {
    panel.append(button(names[move.promotion], () => playMove(move)));
  }
}

async function clickSquare(index) {
  if (busy || state.cursor !== state.total || state.result) return;
  stopPlayback();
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
      const last = state.history[state.cursor - 1]?.code;
      cell.classList.toggle("last", !!last && [last.slice(0,2), last.slice(2,4)].includes(name));
      cell.classList.toggle("checked", state.check && piece === (state.white ? "K" : "k"));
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
  byId("moveNumber").textContent = state.move_number;
  byId("lastMove").textContent = state.last_move || "Opening position";
  const margin = state.material;
  byId("material").textContent = margin === 0 ? "Even" :
    (margin > 0 ? "White" : "Black") + " +" + (Math.abs(margin) / 100) + " pawns";
  const captures = byId("captured");
  captures.replaceChildren();
  for (const piece of state.captured) {
    const icon = document.createElement("span");
    icon.textContent = symbols[piece];
    icon.title = (piece === piece.toUpperCase() ? "White " : "Black ") + names[piece.toLowerCase()];
    icon.setAttribute("aria-label", icon.title);
    captures.append(icon);
  }
  if (!state.captured.length) captures.textContent = "None";
  const list = byId("history");
  list.replaceChildren();
  if (!state.history.length) list.textContent = "Click a piece, then a highlighted destination.";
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
  stopPlayback();
  if (!busy) snapshot(index).catch(error => message(error.message));
}

byId("flip").onclick = () => { flipped = !flipped; renderBoard(); };
byId("first").onclick = () => visit(0);
byId("previous").onclick = () => visit(state.cursor-1);
byId("next").onclick = () => visit(state.cursor+1);
byId("live").onclick = () => visit();
byId("bot").onclick = () => order("bot", {style:byId("style").value});
byId("finish").onclick = togglePlayback;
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
