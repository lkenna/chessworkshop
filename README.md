# Chess Workshop

Play chess, run computer games quickly, and use the same engine to try rule changes. This project implements its own chess rules in Python. It runs offline with Python 3.10+ and its standard library. No build, pip install, chess package, or external engine is required.

## Play a game

From the extracted repository folder:

```sh
python3 -m chessworkshop
```

The default interactive command opens the local browser board. Click a piece to see its legal destinations, then click a destination to move. Enable **Computer replies after my move** to play against the selected computer style. The position panel tracks captures, material and the last move, including while browsing history. A checked king is highlighted. The service prints its loopback URL if the browser needs to be opened manually.

Use `python3 -m chessworkshop --terminal` for two people at one keyboard, or `python3 -m chessworkshop --opponent active` for terminal play against the computer. Piped input continues to use terminal mode. Browser state lasts while the server runs; export PGN to keep the moves across restarts.

## Simulate

```sh
python3 -m chessworkshop --simulate 10 --seed 42
```

This runs ten games and reports each score and ending. An asterisk means the simulation reached its half-move limit. A capped game earns neither player a result. Omit the seed for a fresh run. Choose `random`, `material`, or `active` for either color.

```sh
python3 -m chessworkshop --paired 5 --white active --black material --seed 42
```

This plays ten games, alternating which style has White on each seed. At the terminal board, `simulate` samples from your current game; `compare` lets you try two candidate moves and inspect the resulting games. Neither command changes the live position.

## Work with a position

- Enter moves in short algebraic notation (`Nf3`, `O-O`, `exd6`) or square coordinates (`g1f3`, `e7e8n`).
- `inspect e4` lists which pieces cover e4. `stats` explains material and control. `hint` searches a short line using the built-in evaluator.
- `edit` sets up a custom position. You can also pass a quoted position with `--fen`.
- `review` steps through your own game and can fork a continuation. `save` and `load` use a local JSON save. `archive` keeps chosen games and notes in SQLite under the ignored .chessworkshop directory.
- `claim` claims a threefold or fifty-move draw in the current position. `claim MOVE` claims on a legal intended move. Fivefold repetition and 75 moves by each side without a pawn move or capture are automatic. The engine also recognizes stalemate, checkmate, and common insufficient-material positions. It does not exhaustively prove every possible blocked dead position.
- Simulation, extension tests and interactive play all start from ordinary chess. There are no premade demo matches or active powers.

## Extend and verify

Board geometry, castling, promotion, en passant and king safety live in `chessworkshop/board.py`. The `StandardRules` object in `game.py` supplies legal moves, move application, repetition identity and insufficient-material rules. Pass a rules object to `Game` for isolated experiments. `counts.compare_rules` finds the first divergence between two rules implementations. Introducing persistent power state also requires extending serialization and repetition identity.

```sh
python3 -m unittest discover -s tests -v
python3 -m chessworkshop --audit
python3 -m chessworkshop --perft 4
```

The last command must print **197281** for the opening position. The audit also checks legal play against board inspection, undo, notation, archive recovery, and paired simulations.

## Taiga

Mount the release attachment `chessworkshop-taiga.zip` at `/workspace` before Turn 1. Every parallel task can start from the identical zip. To play from the sandbox terminal:

```sh
cd /workspace/chessworkshop && python3 -m chessworkshop --board
```

To rebuild and verify the upload from a checkout:

```sh
python3 delivery/package.py ../chessworkshop-taiga.zip --verify
```

The packager selects project source, tests, web assets, notice, instructions, and the root .gitignore. It extracts the result into a temporary directory, runs the tests and system checks, simulates games, and plays a terminal game through checkmate.
